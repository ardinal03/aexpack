"""Unified package and storage breakdown models."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class PackageKind(str, Enum):
    APP = "app"
    BASE = "base"
    RUNTIME = "runtime"
    LIBRARY = "library"
    KERNEL = "kernel"
    SYSTEM = "system"


@dataclass(slots=True)
class RevisionInfo:
    revision: str
    version: str
    active: bool
    size_bytes: int
    channel: str = ""
    status: str = "active"


@dataclass(slots=True)
class StorageBreakdown:
    active_bytes: int = 0
    obsolete_revisions_bytes: int = 0
    user_data_bytes: int = 0
    system_data_bytes: int = 0
    system_data_partial: bool = False

    @property
    def total_bytes(self) -> int:
        return (
            self.active_bytes
            + self.obsolete_revisions_bytes
            + self.user_data_bytes
            + self.system_data_bytes
        )

    @property
    def reclaimable_bytes(self) -> int:
        return self.obsolete_revisions_bytes


@dataclass(slots=True)
class PackageRecord:
    id: str
    name: str
    backend: str  # "snap" | "apt"
    version: str
    summary: str = ""
    kind: PackageKind = PackageKind.APP
    install_reason: str = "manual"  # "manual" | "auto"
    channel: str = ""
    base_snap: Optional[str] = None
    is_orphaned: bool = False
    is_running: bool = False
    is_held: bool = False
    is_protected: bool = False
    protection_reason: Optional[str] = None
    revisions: list[RevisionInfo] = field(default_factory=list)
    storage: StorageBreakdown = field(default_factory=StorageBreakdown)
    related_packages: list[str] = field(default_factory=list)
    user_data_path: Optional[str] = None
    system_data_path: Optional[str] = None

    @property
    def obsolete_revisions(self) -> list[RevisionInfo]:
        return [rev for rev in self.revisions if not rev.active]

    @property
    def has_obsolete_revisions(self) -> bool:
        return any(not rev.active for rev in self.revisions)

    @property
    def reclaimable_bytes(self) -> int:
        if self.is_orphaned and not self.is_protected:
            return self.storage.total_bytes
        return self.storage.reclaimable_bytes
