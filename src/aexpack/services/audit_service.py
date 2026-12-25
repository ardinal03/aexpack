"""AuditService coordinating Snap + APT scans and SafetyEngine annotation (GTK-free)."""

from __future__ import annotations

from datetime import datetime
import os
import shutil
from pathlib import Path
from typing import Optional

from aexpack.backends.apt_backend import AptBackend
from aexpack.backends.flatpak_backend import FlatpakBackend
from aexpack.backends.snap_backend import SnapBackend
from aexpack.i18n import _
from aexpack.models import AuditReport, CleanupCategory, DiskPartitionInfo
from aexpack.services.safety_engine import SafetyEngine


def read_disk_partitions() -> list[DiskPartitionInfo]:
    """Read disk usage for / and /home (if mounted on a separate device)."""
    partitions: list[DiskPartitionInfo] = []
    seen_devs: set[int] = set()
    for mount in ("/", str(Path.home())):
        try:
            st = os.stat(mount)
            if st.st_dev in seen_devs:
                continue
            seen_devs.add(st.st_dev)
            usage = shutil.disk_usage(mount)
            label = "/" if mount == "/" else "/home"
            partitions.append(
                DiskPartitionInfo(
                    mount_point=label,
                    total_bytes=usage.total,
                    used_bytes=usage.used,
                    free_bytes=usage.free,
                )
            )
        except OSError:
            continue
    return partitions


class AuditService:
    """Runs unprivileged package and storage audits across Snap, APT, and optional Flatpak."""

    def __init__(
        self,
        snap_backend: Optional[SnapBackend] = None,
        apt_backend: Optional[AptBackend] = None,
        flatpak_backend: Optional[FlatpakBackend] = None,
        safety_engine: Optional[SafetyEngine] = None,
    ) -> None:
        self.snap_backend = snap_backend or SnapBackend()
        self.apt_backend = apt_backend or AptBackend()
        self.flatpak_backend = flatpak_backend or FlatpakBackend()
        self.safety_engine = safety_engine or SafetyEngine()

    def run_audit(self) -> AuditReport:
        packages = []
        cleanup_items = []
        updates = []
        warnings = []

        if self.snap_backend.is_available():
            s_pkgs, s_clean, s_upd, s_warn = self.snap_backend.scan()
            packages.extend(s_pkgs)
            cleanup_items.extend(s_clean)
            updates.extend(s_upd)
            warnings.extend(s_warn)
        else:
            warnings.append(_("Snap backend not detected on this system."))

        if self.apt_backend.is_available():
            a_pkgs, a_clean, a_upd, a_warn = self.apt_backend.scan()
            packages.extend(a_pkgs)
            cleanup_items.extend(a_clean)
            updates.extend(a_upd)
            warnings.extend(a_warn)
        else:
            warnings.append(_("APT backend not detected on this system."))

        # Optional Flatpak backend: silently skipped when Flatpak is not installed
        if self.flatpak_backend.is_available():
            f_pkgs, f_clean, f_upd, f_warn = self.flatpak_backend.scan()
            packages.extend(f_pkgs)
            cleanup_items.extend(f_clean)
            updates.extend(f_upd)
            warnings.extend(f_warn)

        snap_cache_scanned = not any(
            item.category == CleanupCategory.SNAP_CACHE and item.requires_privileged_scan
            for item in cleanup_items
        )

        report = AuditReport(
            scanned_at=datetime.now(),
            packages=packages,
            cleanup_items=cleanup_items,
            updates=updates,
            snap_refresh_retain=self.snap_backend.refresh_retain,
            snap_cache_scanned=snap_cache_scanned,
            snap_loop_mounts=self.snap_backend.loop_mounts,
            snap_refresh_last=self.snap_backend.refresh_last,
            snap_refresh_next=self.snap_backend.refresh_next,
            snap_held_packages=list(self.snap_backend.held_snaps),
            running_snaps=set(self.snap_backend.running_snaps),
            apt_held_packages=list(self.apt_backend.held_packages),
            apt_broken_packages=list(self.apt_backend.broken_packages),
            apt_lists_refreshed_at=self.apt_backend.lists_refreshed_at,
            disk_partitions=read_disk_partitions(),
            warnings=warnings,
        )
        return self.safety_engine.annotate_report(report)

    @staticmethod
    def apply_protected_cache_probe(report: AuditReport, cache_bytes: int, file_count: int) -> None:
        """Update the /var/lib/snapd/cache item in-place after a privileged probe."""
        for item in report.cleanup_items:
            if item.item_id == "snap:cache:snapd":
                item.size_bytes = cache_bytes
                item.requires_privileged_scan = False
                item.selected_by_default = cache_bytes > 0
                item.subtitle = _("{count} cached file(s) in /var/lib/snapd/cache").format(count=file_count)
                break
        report.snap_cache_scanned = True
