"""Cleanup & maintenance history log stored in ~/.local/share/aexpack/history.json."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

MAX_HISTORY_ENTRIES = 200


def default_history_path() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".local" / "share")
    return base / "aexpack" / "history.json"


@dataclass(slots=True)
class HistoryEntry:
    timestamp: str
    title: str
    succeeded: int
    failed: int
    reclaimed_bytes: int
    actions: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass(slots=True)
class HistoryStats:
    total_runs: int
    total_reclaimed_bytes: int
    total_succeeded_actions: int
    total_failed_actions: int
    last_run_at: Optional[str]


class HistoryService:
    """Persists execution records and computes cumulative reclaimed-space stats."""

    def __init__(self, history_path: Optional[Path] = None) -> None:
        self.history_path = history_path or default_history_path()

    def list_entries(self) -> list[HistoryEntry]:
        if not self.history_path.is_file():
            return []
        try:
            raw = json.loads(self.history_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []

        entries: list[HistoryEntry] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            entries.append(
                HistoryEntry(
                    timestamp=str(item.get("timestamp") or ""),
                    title=str(item.get("title") or ""),
                    succeeded=int(item.get("succeeded") or 0),
                    failed=int(item.get("failed") or 0),
                    reclaimed_bytes=int(item.get("reclaimed_bytes") or 0),
                    actions=[str(a) for a in (item.get("actions") or [])],
                    errors=[str(e) for e in (item.get("errors") or [])],
                )
            )
        return entries

    def record(
        self,
        title: str,
        succeeded: int,
        failed: int,
        reclaimed_bytes: int,
        actions: list[str],
        errors: list[str],
        timestamp: Optional[str] = None,
    ) -> HistoryEntry:
        entry = HistoryEntry(
            timestamp=timestamp or datetime.now().isoformat(timespec="seconds"),
            title=title,
            succeeded=succeeded,
            failed=failed,
            reclaimed_bytes=max(0, int(reclaimed_bytes)),
            actions=list(actions[:50]),
            errors=list(errors[:20]),
        )
        entries = self.list_entries()
        entries.insert(0, entry)
        entries = entries[:MAX_HISTORY_ENTRIES]
        self._write(entries)
        return entry

    def clear(self) -> None:
        self._write([])

    def get_stats(self) -> HistoryStats:
        entries = self.list_entries()
        return HistoryStats(
            total_runs=len(entries),
            total_reclaimed_bytes=sum(e.reclaimed_bytes for e in entries),
            total_succeeded_actions=sum(e.succeeded for e in entries),
            total_failed_actions=sum(e.failed for e in entries),
            last_run_at=entries[0].timestamp if entries else None,
        )

    def _write(self, entries: list[HistoryEntry]) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.history_path.parent.chmod(0o700)
        except OSError:
            pass
        tmp = self.history_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps([asdict(e) for e in entries], indent=2),
            encoding="utf-8",
        )
        try:
            tmp.chmod(0o600)
        except OSError:
            pass
        tmp.replace(self.history_path)
