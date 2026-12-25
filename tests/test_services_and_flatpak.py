"""Unit tests for Phase 2 features: History, Settings, Monitor, Flatpak, and .po->.mo i18n."""

from __future__ import annotations

import gettext
import importlib.util
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from aexpack.backends.flatpak_backend import FlatpakBackend, parse_human_size_bytes
from aexpack.models import AuditReport, CleanupCategory, CleanupItem
from aexpack.services.history_service import HistoryService
from aexpack.services.monitor_service import MonitorService, render_systemd_units
from aexpack.services.safety_engine import SafetyEngine
from aexpack.services.settings_service import AEXPackSettings, SettingsService


class _FakeAuditService:
    def __init__(self, reclaimable_bytes: int) -> None:
        self._bytes = reclaimable_bytes

    def run_audit(self) -> AuditReport:
        return AuditReport(
            scanned_at=datetime.now(),
            cleanup_items=[
                CleanupItem(
                    item_id="fake:1",
                    backend="snap",
                    category=CleanupCategory.SNAP_OLD_REVISIONS,
                    title="app (rev 1)",
                    subtitle="old",
                    size_bytes=self._bytes,
                    requires_root=True,
                    target_ref={"snap": "app", "revision": "1"},
                )
            ],
        )


class TestPhase2Features(unittest.TestCase):
    def test_history_service_persistence_and_stats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svc = HistoryService(history_path=Path(tmp) / "history.json")
            self.assertEqual(svc.get_stats().total_runs, 0)

            svc.record("Cleanup 1", succeeded=3, failed=0, reclaimed_bytes=150_000_000, actions=["a", "b"], errors=[])
            svc.record("Cleanup 2", succeeded=1, failed=1, reclaimed_bytes=50_000_000, actions=["c"], errors=["boom"])

            reloaded = HistoryService(history_path=Path(tmp) / "history.json")
            stats = reloaded.get_stats()
            self.assertEqual(stats.total_runs, 2)
            self.assertEqual(stats.total_reclaimed_bytes, 200_000_000)
            self.assertEqual(stats.total_succeeded_actions, 4)
            self.assertEqual(stats.total_failed_actions, 1)
            self.assertEqual(reloaded.list_entries()[0].title, "Cleanup 2")

            reloaded.clear()
            self.assertEqual(reloaded.get_stats().total_runs, 0)

    def test_settings_and_monitor_threshold_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = SettingsService(config_path=Path(tmp) / "settings.json")
            self.assertEqual(cfg.load().theme, "system")

            for theme_val in ("system", "dark", "light"):
                cfg.save(AEXPackSettings(theme=theme_val, language="id", notify_enabled=True, notify_threshold_mb=200, notify_interval_hours=12))
                loaded = cfg.load()
                self.assertEqual(loaded.theme, theme_val)

            # Unknown legacy/corrupted theme values must safely fall back to native "system"
            cfg.config_path.write_text('{"theme": "unknown-legacy"}', encoding="utf-8")
            self.assertEqual(cfg.load().theme, "system")

            cfg.save(AEXPackSettings(language="id", notify_enabled=True, notify_threshold_mb=200, notify_interval_hours=12))
            loaded = cfg.load()
            self.assertEqual(loaded.theme, "system")
            self.assertEqual(loaded.language, "id")
            self.assertEqual(loaded.notify_threshold_mb, 200)
            self.assertEqual(loaded.notify_interval_hours, 12)

            svc_unit, tmr_unit = render_systemd_units(12, exec_cmd="/usr/bin/aexpack --check-threshold --notify")
            self.assertIn("ExecStart=/usr/bin/aexpack --check-threshold --notify", svc_unit)
            self.assertIn("OnUnitActiveSec=12h", tmr_unit)

            mon_exceeded = MonitorService(
                systemd_user_dir=Path(tmp) / "systemd",
                settings_service=cfg,
                audit_service=_FakeAuditService(350_000_000),  # type: ignore[arg-type]
            )
            res = mon_exceeded.check_threshold(notify=False)
            self.assertTrue(res.exceeded)
            self.assertFalse(res.notified)

            mon_below = MonitorService(
                systemd_user_dir=Path(tmp) / "systemd",
                settings_service=cfg,
                audit_service=_FakeAuditService(50_000_000),  # type: ignore[arg-type]
            )
            res2 = mon_below.check_threshold(notify=False)
            self.assertFalse(res2.exceeded)

    def test_flatpak_backend_analysis_and_safety_plan(self) -> None:
        self.assertEqual(parse_human_size_bytes("412.5 MB"), 412_500_000)
        self.assertEqual(parse_human_size_bytes("1.5 GB"), 1_500_000_000)

        with tempfile.TemporaryDirectory() as tmp:
            var_app = Path(tmp) / "app"
            var_app.mkdir()
            (var_app / "org.mozilla.firefox").mkdir()
            (var_app / "org.mozilla.firefox" / "data.bin").write_bytes(b"a" * 4096)
            (var_app / "org.old.removed").mkdir()
            (var_app / "org.old.removed" / "leftover.bin").write_bytes(b"b" * 8192)

            backend = FlatpakBackend(user_data_dir=var_app)
            installed = [
                {
                    "app_id": "org.mozilla.firefox",
                    "version": "135.0",
                    "branch": "stable",
                    "size_bytes": 250_000_000,
                    "installation": "system",
                    "options": "system,current",
                    "title": "Firefox",
                    "summary": "Web browser",
                    "ref": "app/org.mozilla.firefox/x86_64/stable",
                },
                {
                    "app_id": "org.freedesktop.Platform",
                    "version": "23.08",
                    "branch": "23.08",
                    "size_bytes": 600_000_000,
                    "installation": "user",
                    "options": "user,runtime",
                    "title": "Freedesktop Platform",
                    "summary": "Runtime",
                    "ref": "runtime/org.freedesktop.Platform/x86_64/23.08",
                },
            ]
            pkgs, items = backend.analyze_flatpak_state(installed, unused_refs={"org.freedesktop.Platform/23.08"})
            self.assertEqual(len(pkgs), 2)

            by_cat = {i.category: i for i in items}
            self.assertIn(CleanupCategory.FLATPAK_UNUSED_RUNTIMES, by_cat)
            self.assertIn(CleanupCategory.FLATPAK_ORPHAN_USER_DATA, by_cat)
            self.assertTrue(by_cat[CleanupCategory.FLATPAK_ORPHAN_USER_DATA].supports_trash)

            plan = SafetyEngine().build_cleanup_plan(items, trash_user_data=True)
            # Both items are user-scoped -> zero root required!
            self.assertEqual(len(plan.user_actions), 2)
            self.assertEqual(len(plan.privileged_actions), 0)

    def test_compile_po_and_indonesian_gettext_translation(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        spec = importlib.util.spec_from_file_location("compile_po", repo_root / "scripts" / "compile-po.py")
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            locale_dir = Path(tmp) / "locale"
            count = mod.compile_all(repo_root, locale_dir)
            self.assertGreaterEqual(count, 1)

            tr = gettext.translation("aexpack", localedir=str(locale_dir), languages=["id"], fallback=False)
            self.assertEqual(tr.gettext("Overview"), "Ringkasan")
            self.assertEqual(tr.gettext("Reclaimable Space"), "Ruang Bisa Dibebaskan")
            self.assertEqual(tr.gettext("Cleanup History & Statistics"), "Riwayat Pembersihan & Statistik")


if __name__ == "__main__":
    unittest.main()
