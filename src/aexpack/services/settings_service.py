"""Persistent user settings stored in XDG config directory (~/.config/aexpack/settings.json)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional


def default_config_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "aexpack" / "settings.json"


@dataclass(slots=True)
class AEXPackSettings:
    theme: str = "system"  # "system" (Follow Ubuntu/GNOME) | "dark" | "light"
    language: str = "auto"  # "auto" | "en" | "id"
    notify_enabled: bool = False
    notify_threshold_mb: int = 500
    notify_interval_hours: int = 24
    trash_user_data_default: bool = True


class SettingsService:
    """Loads and saves AEXPack user preferences."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.config_path = config_path or default_config_path()

    def load(self) -> AEXPackSettings:
        if not self.config_path.is_file():
            return AEXPackSettings()
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AEXPackSettings()

        theme = str(raw.get("theme", "system"))
        if theme not in ("system", "dark", "light"):
            theme = "system"

        lang = str(raw.get("language", "auto"))
        if lang not in ("auto", "en", "id"):
            lang = "auto"

        threshold = int(raw.get("notify_threshold_mb", 500))
        threshold = max(50, min(50_000, threshold))

        interval = int(raw.get("notify_interval_hours", 24))
        interval = max(1, min(168, interval))

        return AEXPackSettings(
            theme=theme,
            language=lang,
            notify_enabled=bool(raw.get("notify_enabled", False)),
            notify_threshold_mb=threshold,
            notify_interval_hours=interval,
            trash_user_data_default=bool(raw.get("trash_user_data_default", True)),
        )

    def save(self, settings: AEXPackSettings) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.config_path.parent.chmod(0o700)
        except OSError:
            pass
        tmp = self.config_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(self.config_path)
