"""Update model shared by Snap and APT backends."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(slots=True)
class UpdateItem:
    id: str
    name: str
    backend: str  # "snap" | "apt"
    current_version: str
    target_version: str
    summary: str = ""
    download_bytes: Optional[int] = None
    channel: str = ""
