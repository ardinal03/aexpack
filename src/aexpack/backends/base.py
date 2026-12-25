"""Abstract backend adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from aexpack.models import CleanupItem, PackageRecord, UpdateItem


class BackendAdapter(ABC):
    """Read-only package & storage inspection interface for a package backend."""

    name: str = ""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this backend is present on the host."""

    @abstractmethod
    def scan(self) -> tuple[list[PackageRecord], list[CleanupItem], list[UpdateItem], list[str]]:
        """Scan installed packages, reclaimable cleanup items, available updates, and warnings."""
