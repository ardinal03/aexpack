"""Optional pluggable Flatpak backend adapter (activates only when `flatpak` is installed)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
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
from aexpack.utils.formatting import dir_size_safe

SIZE_UNIT_RE = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*([kKmMgGtT]?i?[bB]?)\s*$")


def parse_human_size_bytes(text: str) -> int:
    """Parse Flatpak size strings like '412.5 MB', '1.2 GB', '850 kB' into bytes."""
    m = SIZE_UNIT_RE.match(text.replace("\xa0", " ").strip())
    if not m:
        return 0
    num = float(m.group(1).replace(",", "."))
    unit = m.group(2).lower()
    multipliers = {
        "": 1,
        "b": 1,
        "kb": 1_000,
        "kib": 1_024,
        "k": 1_000,
        "mb": 1_000_000,
        "mib": 1_048_576,
        "m": 1_000_000,
        "gb": 1_000_000_000,
        "gib": 1_073_741_824,
        "g": 1_000_000_000,
        "tb": 1_000_000_000_000,
        "tib": 1_099_511_627_776,
    }
    return int(num * multipliers.get(unit, 1))


class FlatpakBackend(BackendAdapter):
    """Inspects Flatpak apps, unused runtimes, orphaned ~/.var/app data, and updates."""

    name = "flatpak"

    def __init__(self, user_data_dir: Optional[Path] = None) -> None:
        self.user_data_dir = user_data_dir or (Path.home() / ".var" / "app")

    def is_available(self) -> bool:
        return shutil.which("flatpak") is not None

    def scan(self) -> tuple[list[PackageRecord], list[CleanupItem], list[UpdateItem], list[str]]:
        if not self.is_available():
            return [], [], [], []

        warnings: list[str] = []
        installed_raw = self._query_installed(warnings)
        unused_refs = self._query_unused_refs()
        updates = self._query_updates(installed_raw)

        packages, cleanup_items = self.analyze_flatpak_state(installed_raw, unused_refs)
        return packages, cleanup_items, updates, warnings

    def _query_installed(self, warnings: list[str]) -> list[dict[str, Any]]:
        env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
        proc = subprocess.run(
            [
                "flatpak",
                "list",
                "--columns=application,version,branch,size,installation,options,name,description,ref",
            ],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        if proc.returncode != 0:
            warnings.append(f"Failed to query Flatpak packages: {proc.stderr.strip()}")
            return []

        rows: list[dict[str, Any]] = []
        for line in proc.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            while len(parts) < 9:
                parts.append("")
            rows.append(
                {
                    "app_id": parts[0].strip(),
                    "version": parts[1].strip(),
                    "branch": parts[2].strip(),
                    "size_bytes": parse_human_size_bytes(parts[3]),
                    "installation": parts[4].strip() or "system",
                    "options": parts[5].strip(),
                    "title": parts[6].strip(),
                    "summary": parts[7].strip(),
                    "ref": parts[8].strip(),
                }
            )
        return rows

    def _query_unused_refs(self) -> set[str]:
        """Dry-run `flatpak uninstall --unused --assumeno` to identify unused runtime refs."""
        env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
        unused: set[str] = set()
        for scope in ("--system", "--user"):
            proc = subprocess.run(
                ["flatpak", "uninstall", scope, "--unused", "--assumeno"],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            combined = proc.stdout + "\n" + proc.stderr
            for line in combined.splitlines():
                # Lines typically look like: " 1.  org.freedesktop.Platform  23.08  r"
                m = re.match(r"^\s*\d+\.\s+([A-Za-z0-9._-]+)\s+([A-Za-z0-9._-]+)", line)
                if m:
                    unused.add(f"{m.group(1)}/{m.group(2)}")
                    unused.add(m.group(1))
        return unused

    def _query_updates(self, installed_raw: list[dict[str, Any]]) -> list[UpdateItem]:
        env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
        by_id = {r["app_id"]: r for r in installed_raw if r.get("app_id")}
        proc = subprocess.run(
            ["flatpak", "remote-ls", "--updates", "--columns=application,version,branch,name"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        if proc.returncode != 0:
            return []
        updates: list[UpdateItem] = []
        for line in proc.stdout.splitlines():
            if not line.strip():
                continue
            parts = line.split("\t")
            app_id = parts[0].strip()
            if not app_id:
                continue
            target_ver = parts[1].strip() if len(parts) > 1 and parts[1].strip() else (parts[2].strip() if len(parts) > 2 else "latest")
            curr = by_id.get(app_id, {})
            updates.append(
                UpdateItem(
                    id=f"flatpak:{app_id}",
                    name=app_id,
                    backend="flatpak",
                    current_version=str(curr.get("version") or curr.get("branch") or "?"),
                    target_version=target_ver,
                    summary=str(curr.get("summary") or (parts[3].strip() if len(parts) > 3 else "")),
                    channel=str(curr.get("branch") or ""),
                )
            )
        return updates

    def analyze_flatpak_state(
        self,
        installed_raw: list[dict[str, Any]],
        unused_refs: set[str],
    ) -> tuple[list[PackageRecord], list[CleanupItem]]:
        """Pure Flatpak analysis (testable with fixtures)."""
        packages: list[PackageRecord] = []
        cleanup_items: list[CleanupItem] = []
        installed_app_ids: set[str] = set()

        for entry in sorted(installed_raw, key=lambda r: (r.get("app_id", ""), r.get("branch", ""))):
            app_id = str(entry.get("app_id") or "")
            if not app_id:
                continue
            branch = str(entry.get("branch") or "")
            options = str(entry.get("options") or "")
            is_runtime = "runtime" in options.lower()
            if not is_runtime:
                installed_app_ids.add(app_id)

            size_bytes = int(entry.get("size_bytes") or 0)
            installation = str(entry.get("installation") or "system")
            ref_key = f"{app_id}/{branch}" if branch else app_id
            is_unused = is_runtime and (ref_key in unused_refs or app_id in unused_refs)

            user_dir = self.user_data_dir / app_id
            user_bytes = 0
            user_path_str: Optional[str] = None
            if not is_runtime and user_dir.is_dir():
                user_bytes, _p = dir_size_safe(user_dir)
                user_path_str = str(user_dir)

            record = PackageRecord(
                id=f"flatpak:{ref_key}",
                name=app_id,
                backend="flatpak",
                version=str(entry.get("version") or branch or ""),
                summary=str(entry.get("summary") or entry.get("title") or ""),
                kind=PackageKind.RUNTIME if is_runtime else PackageKind.APP,
                install_reason="auto" if is_runtime else "manual",
                channel=branch,
                is_orphaned=is_unused,
                revisions=[
                    RevisionInfo(
                        revision=branch or "stable",
                        version=str(entry.get("version") or branch or ""),
                        active=True,
                        size_bytes=size_bytes,
                        channel=branch,
                        status=installation,
                    )
                ],
                storage=StorageBreakdown(active_bytes=size_bytes, user_data_bytes=user_bytes),
                user_data_path=user_path_str,
            )
            packages.append(record)

            if is_unused:
                cleanup_items.append(
                    CleanupItem(
                        item_id=f"flatpak:unused:{ref_key}",
                        backend="flatpak",
                        category=CleanupCategory.FLATPAK_UNUSED_RUNTIMES,
                        title=f"{app_id} ({branch})" if branch else app_id,
                        subtitle=_("Unused Flatpak runtime ({scope})").format(scope=installation),
                        size_bytes=size_bytes,
                        requires_root=(installation != "user"),
                        target_ref={"ref": str(entry.get("ref") or ref_key), "app_id": app_id, "scope": installation},
                        risk_level=RiskLevel.SAFE,
                        selected_by_default=True,
                    )
                )

        # Orphaned ~/.var/app/<app_id> user data directories
        if self.user_data_dir.is_dir():
            try:
                for entry in sorted(self.user_data_dir.iterdir()):
                    if not entry.is_dir() or entry.is_symlink():
                        continue
                    if entry.name not in installed_app_ids:
                        size_bytes, _p = dir_size_safe(entry)
                        cleanup_items.append(
                            CleanupItem(
                                item_id=f"flatpak:orphan_user:{entry.name}",
                                backend="flatpak",
                                category=CleanupCategory.FLATPAK_ORPHAN_USER_DATA,
                                title=f"~/.var/app/{entry.name}",
                                subtitle=_("Leftover user data from uninstalled Flatpak '{name}'").format(
                                    name=entry.name
                                ),
                                size_bytes=size_bytes,
                                requires_root=False,
                                supports_trash=True,
                                target_ref={"app_id": entry.name, "path": str(entry)},
                                risk_level=RiskLevel.SAFE,
                                selected_by_default=True,
                            )
                        )
            except OSError:
                pass

        return packages, cleanup_items
