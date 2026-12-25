"""Formatting and safe filesystem sizing helpers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


def format_bytes(num_bytes: Optional[int]) -> str:
    """Format byte counts into human-readable IEC/SI units (B, KB, MB, GB)."""
    if num_bytes is None:
        return "Protected"
    if num_bytes < 0:
        return "0 B"
    if num_bytes < 1000:
        return f"{num_bytes} B"

    units = ["KB", "MB", "GB", "TB"]
    value = float(num_bytes)
    for unit in units:
        value /= 1000.0
        if value < 1000.0 or unit == units[-1]:
            if value >= 100:
                return f"{value:.0f} {unit}"
            if value >= 10:
                return f"{value:.1f} {unit}"
            return f"{value:.2f} {unit}"
    return f"{num_bytes} B"


def dir_size_safe(path: Path | str) -> tuple[int, bool]:
    """Compute recursive directory size without following symlinks.

    Returns (total_bytes, has_permission_errors). Never raises on missing or
    unreadable subtrees.
    """
    root = Path(path)
    if not root.exists():
        return 0, False

    total = 0
    partial = False
    stack: list[Path] = [root]

    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            stat_res = entry.stat(follow_symlinks=False)
                            # Prefer actual allocated blocks if available, fallback to st_size
                            blocks = getattr(stat_res, "st_blocks", 0)
                            size = blocks * 512 if blocks > 0 else stat_res.st_size
                            total += size
                    except PermissionError:
                        partial = True
                    except OSError:
                        continue
        except PermissionError:
            partial = True
        except OSError:
            continue

    return total, partial
