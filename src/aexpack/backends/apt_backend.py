"""Read-only APT backend adapter using python3-apt and /var/cache/apt/archives."""

from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from aexpack.backends.base import BackendAdapter
from aexpack.i18n import _
from aexpack.models import (
    CleanupCategory,
    CleanupItem,
    PackageKind,
    PackageRecord,
    RevisionInfo,
    RiskLevel,
    StorageBreakdown,
    UpdateItem,
)

KERNEL_PKG_RE = re.compile(
    r"^linux-(?:image|modules|modules-extra|headers)-([0-9]+\.[0-9]+\.[0-9]+-[0-9]+-[a-z0-9-]+)$"
)


def parse_kernel_sort_key(release: str) -> tuple[int, ...]:
    """Convert kernel release like '7.0.0-48-generic' into a sortable numeric tuple."""
    nums = [int(n) for n in re.findall(r"\d+", release)]
    return tuple(nums)


def inspect_dpkg_health() -> tuple[list[str], list[str]]:
    """Return (held_packages, broken_packages) via read-only dpkg-query."""
    env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
    proc = subprocess.run(
        ["dpkg-query", "-W", "-f=${Package}\t${Status}\n"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    if proc.returncode != 0:
        return [], []
    return parse_dpkg_status_lines(proc.stdout.splitlines())


def parse_dpkg_status_lines(lines: list[str]) -> tuple[list[str], list[str]]:
    """Parse dpkg-query output lines into (held_packages, broken_packages)."""
    held: list[str] = []
    broken: list[str] = []
    for line in lines:
        if "\t" not in line:
            continue
        pkg, status = line.split("\t", 1)
        pkg = pkg.strip()
        status = status.strip()
        if not pkg:
            continue
        tokens = status.split()
        if tokens and tokens[0] == "hold":
            held.append(pkg)
        if any(bad in status for bad in ("half-installed", "half-configured", "reinst-required", "unpacked")):
            broken.append(pkg)
    return sorted(set(held)), sorted(set(broken))


def get_apt_lists_refreshed_at() -> Optional[datetime]:
    """Inspect APT update timestamp read-only via file mtime."""
    candidates = [
        Path("/var/lib/apt/periodic/update-success-stamp"),
        Path("/var/cache/apt/pkgcache.bin"),
        Path("/var/lib/apt/lists"),
    ]
    latest: Optional[float] = None
    for path in candidates:
        try:
            if path.exists():
                mtime = path.stat().st_mtime
                if latest is None or mtime > latest:
                    latest = mtime
        except OSError:
            continue
    return datetime.fromtimestamp(latest) if latest is not None else None
def identify_old_kernel_releases(
    installed_releases: set[str],
    running_release: str,
) -> set[str]:
    """Return kernel releases safe to flag as old.

    Always retains:
    1. The currently running kernel release.
    2. The highest installed kernel release (in case an upgrade awaits reboot).
    """
    if not installed_releases:
        return set()
    newest = max(installed_releases, key=parse_kernel_sort_key)
    protected = {running_release, newest}
    return {rel for rel in installed_releases if rel not in protected}


class AptBackend(BackendAdapter):
    """Inspects installed APT packages, autoremove candidates, residual configs, cache, and old kernels."""

    name = "apt"

    def __init__(
        self,
        apt_cache_dir: Path = Path("/var/cache/apt/archives"),
        running_kernel: Optional[str] = None,
    ) -> None:
        self.apt_cache_dir = apt_cache_dir
        self.running_kernel = running_kernel or os.uname().release
        self.held_packages: list[str] = []
        self.broken_packages: list[str] = []
        self.lists_refreshed_at: Optional[datetime] = None

    def is_available(self) -> bool:
        try:
            import apt  # noqa: F401

            return True
        except ImportError:
            return False

    def scan(self) -> tuple[list[PackageRecord], list[CleanupItem], list[UpdateItem], list[str]]:
        if not self.is_available():
            return [], [], [], [_("python3-apt is not available on this system.")]

        import apt

        warnings: list[str] = []
        try:
            cache = apt.Cache()
        except Exception as exc:
            return [], [], [], [f"Failed to open APT cache: {exc}"]

        self.held_packages, self.broken_packages = inspect_dpkg_health()
        self.lists_refreshed_at = get_apt_lists_refreshed_at()
        held_set = set(self.held_packages)

        packages: list[PackageRecord] = []
        cleanup_items: list[CleanupItem] = []
        updates: list[UpdateItem] = []

        kernel_pkgs_by_release: dict[str, list[Any]] = {}
        autoremove_candidates: list[Any] = []
        rc_packages: list[Any] = []

        for pkg in cache:
            if pkg.is_installed and pkg.installed is not None:
                inst = pkg.installed
                size_bytes = int(inst.installed_size or 0)
                section = str(inst.section or "")
                kind = self._classify_kind(pkg.name, section, bool(pkg.essential))

                rev = RevisionInfo(
                    revision=str(inst.version),
                    version=str(inst.version),
                    active=True,
                    size_bytes=size_bytes,
                    status="installed",
                )

                related: list[str] = []
                try:
                    for dep_group in inst.dependencies[:12]:
                        if dep_group:
                            related.append(dep_group[0].name)
                except Exception:
                    pass

                record = PackageRecord(
                    id=f"apt:{pkg.name}",
                    name=pkg.name,
                    backend="apt",
                    version=str(inst.version),
                    summary=str(inst.summary or ""),
                    kind=kind,
                    install_reason="auto" if pkg.is_auto_installed else "manual",
                    is_orphaned=bool(pkg.is_auto_removable),
                    is_held=(pkg.name in held_set),
                    revisions=[rev],
                    storage=StorageBreakdown(active_bytes=size_bytes),
                    related_packages=sorted(set(related)),
                )
                packages.append(record)

                match = KERNEL_PKG_RE.match(pkg.name)
                if match:
                    kernel_pkgs_by_release.setdefault(match.group(1), []).append(pkg)
                elif pkg.is_auto_removable:
                    autoremove_candidates.append(pkg)

                if pkg.is_upgradable and pkg.candidate is not None:
                    updates.append(
                        UpdateItem(
                            id=f"apt:{pkg.name}",
                            name=pkg.name,
                            backend="apt",
                            current_version=str(inst.version),
                            target_version=str(pkg.candidate.version),
                            summary=str(pkg.candidate.summary or inst.summary or ""),
                            download_bytes=int(pkg.candidate.size or 0),
                        )
                    )
            elif not pkg.is_installed and pkg.has_config_files:
                rc_packages.append(pkg)

        # Old Linux kernels
        old_releases = identify_old_kernel_releases(
            set(kernel_pkgs_by_release.keys()),
            self.running_kernel,
        )
        for release in sorted(old_releases, key=parse_kernel_sort_key):
            for kpkg in kernel_pkgs_by_release.get(release, []):
                inst = kpkg.installed
                size_bytes = int(inst.installed_size or 0) if inst else 0
                cleanup_items.append(
                    CleanupItem(
                        item_id=f"apt:old_kernel:{kpkg.name}",
                        backend="apt",
                        category=CleanupCategory.APT_OLD_KERNELS,
                        title=kpkg.name,
                        subtitle=_("Old Linux kernel ({rel}) — active kernel is {running}").format(
                            rel=release, running=self.running_kernel
                        ),
                        size_bytes=size_bytes,
                        requires_root=True,
                        target_ref={"apt_pkg": kpkg.name, "release": release},
                        risk_level=RiskLevel.SAFE,
                        selected_by_default=bool(kpkg.is_auto_removable),
                    )
                )

        # Unused dependencies (autoremove)
        for pkg in sorted(autoremove_candidates, key=lambda p: p.name):
            inst = pkg.installed
            size_bytes = int(inst.installed_size or 0) if inst else 0
            cleanup_items.append(
                CleanupItem(
                    item_id=f"apt:autoremove:{pkg.name}",
                    backend="apt",
                    category=CleanupCategory.APT_AUTOREMOVE,
                    title=pkg.name,
                    subtitle=str(inst.summary or _("Unused auto-installed dependency")) if inst else "",
                    size_bytes=size_bytes,
                    requires_root=True,
                    target_ref={"apt_pkg": pkg.name},
                    risk_level=RiskLevel.SAFE,
                    selected_by_default=True,
                )
            )

        # Residual configs (dpkg rc state)
        for pkg in sorted(rc_packages, key=lambda p: p.name):
            cleanup_items.append(
                CleanupItem(
                    item_id=f"apt:rc:{pkg.name}",
                    backend="apt",
                    category=CleanupCategory.APT_RESIDUAL_CONFIG,
                    title=pkg.name,
                    subtitle=_("Residual configuration files (status: rc) from removed package"),
                    size_bytes=0,
                    requires_root=True,
                    target_ref={"apt_pkg": pkg.name},
                    risk_level=RiskLevel.SAFE,
                    selected_by_default=True,
                )
            )

        # APT .deb archive cache
        deb_count = 0
        deb_bytes = 0
        if self.apt_cache_dir.is_dir():
            try:
                for entry in self.apt_cache_dir.iterdir():
                    if entry.is_file() and entry.suffix == ".deb":
                        deb_count += 1
                        try:
                            deb_bytes += entry.stat().st_size
                        except OSError:
                            pass
            except OSError:
                pass

        if deb_count > 0 or deb_bytes > 0:
            cleanup_items.append(
                CleanupItem(
                    item_id="apt:cache:archives",
                    backend="apt",
                    category=CleanupCategory.APT_CACHE,
                    title="/var/cache/apt/archives",
                    subtitle=_("{count} cached .deb package files").format(count=deb_count),
                    size_bytes=deb_bytes,
                    requires_root=True,
                    target_ref={"path": str(self.apt_cache_dir), "count": deb_count},
                    risk_level=RiskLevel.SAFE,
                    selected_by_default=True,
                )
            )

        return packages, cleanup_items, updates, warnings

    @staticmethod
    def _classify_kind(name: str, section: str, essential: bool) -> PackageKind:
        if KERNEL_PKG_RE.match(name) or name.startswith("linux-image-") or name.startswith("linux-headers-"):
            return PackageKind.KERNEL
        if essential or section in ("admin", "base", "metapackages"):
            return PackageKind.SYSTEM
        if section.startswith("libs") or section.startswith("oldlibs") or name.startswith("lib"):
            return PackageKind.LIBRARY
        return PackageKind.APP
