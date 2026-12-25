"""Cleanup audit, dry-run planning, and execution event models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from .package import PackageRecord
from .update import UpdateItem


class CleanupCategory(str, Enum):
    SNAP_OLD_REVISIONS = "snap_old_revisions"
    SNAP_CACHE = "snap_cache"
    SNAP_SNAPSHOTS = "snap_snapshots"
    SNAP_ORPHAN_USER_DATA = "snap_orphan_user_data"
    SNAP_ORPHAN_SYSTEM_DATA = "snap_orphan_system_data"
    SNAP_ORPHAN_BASE_RUNTIME = "snap_orphan_base_runtime"
    APT_AUTOREMOVE = "apt_autoremove"
    APT_RESIDUAL_CONFIG = "apt_residual_config"
    APT_CACHE = "apt_cache"
    APT_OLD_KERNELS = "apt_old_kernels"
    FLATPAK_UNUSED_RUNTIMES = "flatpak_unused_runtimes"
    FLATPAK_ORPHAN_USER_DATA = "flatpak_orphan_user_data"


class RiskLevel(str, Enum):
    SAFE = "safe"
    CAUTION = "caution"


@dataclass(slots=True)
class CleanupItem:
    item_id: str
    backend: str  # "snap" | "apt"
    category: CleanupCategory
    title: str
    subtitle: str
    size_bytes: Optional[int]  # None when protected root probe needed
    requires_root: bool
    target_ref: dict[str, Any]
    supports_trash: bool = False
    requires_privileged_scan: bool = False
    risk_level: RiskLevel = RiskLevel.SAFE
    is_protected: bool = False
    protection_reason: Optional[str] = None
    selected_by_default: bool = True


@dataclass(slots=True)
class PlannedAction:
    action_type: str
    description: str
    target_ref: dict[str, Any]
    estimated_bytes: int
    requires_root: bool
    use_trash: bool = False
    source_item_id: str = ""


@dataclass(slots=True)
class DiskPartitionInfo:
    mount_point: str
    total_bytes: int
    used_bytes: int
    free_bytes: int

    @property
    def used_fraction(self) -> float:
        return (self.used_bytes / self.total_bytes) if self.total_bytes > 0 else 0.0


@dataclass(slots=True)
class DryRunPlan:
    user_actions: list[PlannedAction] = field(default_factory=list)
    privileged_actions: list[PlannedAction] = field(default_factory=list)
    blocked_items: list[tuple[str, str]] = field(default_factory=list)  # (title, reason)
    collateral_warnings: list[str] = field(default_factory=list)  # extra reverse-deps affected

    @property
    def total_actions(self) -> int:
        return len(self.user_actions) + len(self.privileged_actions)

    @property
    def total_reclaimable_bytes(self) -> int:
        return sum(a.estimated_bytes for a in self.user_actions) + sum(
            a.estimated_bytes for a in self.privileged_actions
        )

    @property
    def requires_root(self) -> bool:
        return len(self.privileged_actions) > 0


@dataclass(slots=True)
class ExecutionEvent:
    event: str  # "progress" | "item_done" | "error" | "finished"
    step: int = 0
    total: int = 0
    message: str = ""
    reclaimed_bytes: int = 0
    success: bool = True


@dataclass(slots=True)
class ExecutionSummary:
    succeeded: int = 0
    failed: int = 0
    reclaimed_bytes: int = 0
    errors: list[str] = field(default_factory=list)
    logs: list[str] = field(default_factory=list)


@dataclass(slots=True)
class AuditReport:
    scanned_at: datetime
    packages: list[PackageRecord] = field(default_factory=list)
    cleanup_items: list[CleanupItem] = field(default_factory=list)
    updates: list[UpdateItem] = field(default_factory=list)
    snap_refresh_retain: Optional[int] = None
    snap_cache_scanned: bool = False
    snap_loop_mounts: int = 0
    snap_refresh_last: Optional[str] = None
    snap_refresh_next: Optional[str] = None
    snap_held_packages: list[str] = field(default_factory=list)
    running_snaps: set[str] = field(default_factory=set)
    apt_held_packages: list[str] = field(default_factory=list)
    apt_broken_packages: list[str] = field(default_factory=list)
    apt_lists_refreshed_at: Optional[datetime] = None
    disk_partitions: list[DiskPartitionInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def snap_packages(self) -> list[PackageRecord]:
        return [p for p in self.packages if p.backend == "snap"]

    @property
    def apt_packages(self) -> list[PackageRecord]:
        return [p for p in self.packages if p.backend == "apt"]

    @property
    def flatpak_packages(self) -> list[PackageRecord]:
        return [p for p in self.packages if p.backend == "flatpak"]

    @property
    def total_snap_bytes(self) -> int:
        return sum(p.storage.total_bytes for p in self.snap_packages)

    @property
    def total_apt_bytes(self) -> int:
        return sum(p.storage.total_bytes for p in self.apt_packages)

    @property
    def total_flatpak_bytes(self) -> int:
        return sum(p.storage.total_bytes for p in self.flatpak_packages)

    @property
    def total_reclaimable_bytes(self) -> int:
        return sum(
            item.size_bytes
            for item in self.cleanup_items
            if item.size_bytes is not None and not item.is_protected
        )

    def reclaimable_by_backend(self, backend: str) -> int:
        return sum(
            item.size_bytes
            for item in self.cleanup_items
            if item.backend == backend
            and item.size_bytes is not None
            and not item.is_protected
        )
