"""Safe user-space Trash & delete service for orphaned ~/snap/<pkg> directories."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional


def validate_user_snap_path(target_path: Path | str, user_snap_root: Optional[Path] = None) -> Path:
    """Strictly validate that target_path is a direct child directory of ~/snap."""
    return validate_user_app_data_path(target_path, allowed_root=user_snap_root or (Path.home() / "snap"))


def validate_user_app_data_path(target_path: Path | str, allowed_root: Path) -> Path:
    """Strictly validate that target_path is a direct child directory of allowed_root."""
    root = allowed_root.resolve()
    candidate = Path(target_path)

    if candidate.is_symlink():
        raise ValueError(f"Refusing to operate on symlink: {candidate}")

    resolved = candidate.resolve()
    if resolved.parent != root:
        raise ValueError(f"Target path {resolved} is not a direct child of {root}")
    if not resolved.is_dir():
        raise FileNotFoundError(f"Directory does not exist: {resolved}")
    return resolved


def trash_or_delete_user_snap_dir(
    target_path: Path | str,
    use_trash: bool = True,
    user_snap_root: Optional[Path] = None,
) -> str:
    """Move an orphaned ~/snap/<pkg> directory to Freedesktop Trash or delete permanently."""
    return trash_or_delete_user_data_dir(
        target_path,
        allowed_root=user_snap_root or (Path.home() / "snap"),
        use_trash=use_trash,
    )


def trash_or_delete_user_data_dir(
    target_path: Path | str,
    allowed_root: Path,
    use_trash: bool = True,
) -> str:
    """Move an orphaned user app data directory to Freedesktop Trash or delete permanently."""
    validated = validate_user_app_data_path(target_path, allowed_root=allowed_root)

    if use_trash:
        from gi.repository import Gio

        gfile = Gio.File.new_for_path(str(validated))
        gfile.trash(None)
        return f"Moved {validated} to Trash"

    shutil.rmtree(validated)
    return f"Permanently deleted {validated}"
