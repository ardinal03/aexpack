"""Security hardening and GTK4/Libadwaita runtime regression tests."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from aexpack.helper import aexpack_helper
from aexpack.services.privileged_client import _verify_helper_integrity


class TestHardening(unittest.TestCase):
    def test_no_cairo_or_drawing_area_in_source(self) -> None:
        repo_root = Path(__file__).resolve().parent.parent
        src_root = repo_root / "src" / "aexpack"
        banned = ("DrawingArea", "import cairo", "shell=True", "os.system(")
        raw_adw = (
            "Adw.ActionRow(",
            "Adw.ExpanderRow(",
            "Adw.PreferencesGroup(",
            "Adw.SwitchRow(",
            "Adw.SpinRow(",
            "Adw.ComboRow(",
        )
        for py_file in src_root.rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            for tok in banned:
                self.assertNotIn(tok, content, f"Banned token {tok!r} found in {py_file}")
            if "ui" in py_file.parts and py_file.name != "helpers.py":
                for tok in raw_adw:
                    self.assertNotIn(tok, content, f"Raw markup-unsafe {tok!r} found in {py_file}")

        # Validate desktop XML assets
        ET.parse(repo_root / "data" / "io.github.ardinal03.AEXPack.policy.in")
        ET.parse(repo_root / "data" / "io.github.ardinal03.AEXPack.metainfo.xml")

    def test_helper_sanitizes_env_and_enforces_limits(self) -> None:
        with mock.patch.dict(os.environ, {"LD_PRELOAD": "/tmp/evil.so", "PATH": "/tmp/evil"}):
            env = aexpack_helper._sanitized_env({"DEBIAN_FRONTEND": "noninteractive"})
            self.assertEqual(env["PATH"], aexpack_helper.SAFE_PATH)
            self.assertNotIn("LD_PRELOAD", env)
            self.assertEqual(env["DEBIAN_FRONTEND"], "noninteractive")

        huge = '{"actions": [' + ('"x",' * 300_000) + ']}'
        with self.assertRaises(ValueError):
            aexpack_helper.parse_and_validate_payload(huge)

        too_many = '{"actions": [' + ",".join("{}" for _ in range(aexpack_helper.MAX_ACTIONS_PER_BATCH + 1)) + "]}"
        with self.assertRaises(ValueError):
            aexpack_helper.parse_and_validate_payload(too_many)

    def test_helper_rejects_option_injection_and_fails_closed(self) -> None:
        for bad_ref in ("-rf", "--system", "org.evil/../../etc", "org.foo;id"):
            with self.assertRaises(ValueError):
                aexpack_helper.execute_action(
                    {"action_type": "flatpak_remove_package", "target_ref": {"ref": bad_ref}}
                )

        fake_fail = subprocess.CompletedProcess(args=["snap"], returncode=1, stdout="", stderr="snapd down")
        with mock.patch.object(aexpack_helper.subprocess, "run", return_value=fake_fail):
            with self.assertRaises(RuntimeError):
                aexpack_helper._get_installed_snap_names()

        # snap_remove_revision must refuse active revisions and allow only disabled revisions
        fake_snap_list = subprocess.CompletedProcess(
            args=["snap"],
            returncode=0,
            stdout=(
                "Name   Version  Rev  Tracking       Publisher  Notes\n"
                "brave  1.80     723  latest/stable  brave      -\n"
                "brave  1.79     721  latest/stable  brave      disabled\n"
            ),
            stderr="",
        )
        with mock.patch.object(aexpack_helper.subprocess, "run", return_value=fake_snap_list):
            aexpack_helper._assert_snap_revision_is_disabled("brave", "721")
            with self.assertRaises(PermissionError):
                aexpack_helper._assert_snap_revision_is_disabled("brave", "723")

        # apt_purge_rc must refuse installed packages and allow only config-files (rc) packages
        fake_dpkg_rc = subprocess.CompletedProcess(
            args=["dpkg-query"],
            returncode=0,
            stdout="oldpkg\tdeinstall ok config-files\ncurl\tinstall ok installed\n",
            stderr="",
        )
        with mock.patch.object(aexpack_helper.subprocess, "run", return_value=fake_dpkg_rc):
            aexpack_helper._assert_apt_packages_are_rc(["oldpkg"])
            with self.assertRaises(PermissionError):
                aexpack_helper._assert_apt_packages_are_rc(["curl"])

    def test_indonesian_po_has_full_coverage(self) -> None:
        import ast
        import importlib.util

        repo_root = Path(__file__).resolve().parent.parent
        spec = importlib.util.spec_from_file_location("cpo", repo_root / "scripts" / "compile-po.py")
        assert spec and spec.loader
        cpo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cpo)
        po_map = cpo.parse_po(repo_root / "po" / "id.po")

        used: set[str] = set()
        for pyf in (repo_root / "src" / "aexpack").rglob("*.py"):
            tree = ast.parse(pyf.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_":
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        used.add(node.args[0].value)

        missing = sorted(used - set(po_map.keys()))
        self.assertEqual(missing, [], f"Missing translations in po/id.po: {missing[:10]}")

    def test_all_custom_css_classes_defined_and_valid(self) -> None:
        import re

        repo_root = Path(__file__).resolve().parent.parent
        css_text = (repo_root / "src" / "aexpack" / "ui" / "style.css").read_text(encoding="utf-8")
        defined_classes = set(re.findall(r"\.(aex-[a-z0-9-]+)", css_text))

        cls_re = re.compile(r'add_css_class\(\s*"([^"]+)"\s*\)')
        used_custom_classes: set[str] = set()
        for pyf in (repo_root / "src" / "aexpack" / "ui").rglob("*.py"):
            content = pyf.read_text(encoding="utf-8")
            for cls in cls_re.findall(content):
                self.assertFalse(cls.startswith("aexpack-"), f"Orphan aexpack-* CSS class {cls!r} in {pyf}")
                if cls.startswith("aex-"):
                    self.assertIn(cls, defined_classes, f"CSS class {cls!r} used in {pyf} not defined in style.css")
                    used_custom_classes.add(cls)
        # Also catch helper-returned aex-* class literals (e.g. backend_badge_class, icon classes)
        for pyf in (repo_root / "src" / "aexpack" / "ui").rglob("*.py"):
            used_custom_classes.update(re.findall(r'"(aex-[a-z0-9-]+)"', pyf.read_text(encoding="utf-8")))
        unused = sorted(defined_classes - used_custom_classes)
        self.assertEqual(unused, [], f"Unused custom CSS classes in style.css: {unused}")

    def test_helper_streams_live_log_events(self) -> None:
        emitted: list[dict] = []
        with mock.patch.object(aexpack_helper, "emit", side_effect=emitted.append):
            out = aexpack_helper._run_cmd(["/usr/bin/printf", "Get:1 pkg\\nUnpacking pkg\\nSetting up pkg\\n"], step=1, total=1)
        self.assertIn("Unpacking pkg", out)
        log_msgs = [e["message"] for e in emitted if e.get("event") == "log"]
        self.assertEqual(log_msgs, ["Get:1 pkg", "Unpacking pkg", "Setting up pkg"])

    def test_privileged_client_helper_integrity_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "helper.py"
            p.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            p.chmod(0o755)
            _verify_helper_integrity(p, require_root_owner=False)

            # World-writable must be rejected
            p.chmod(0o777)
            with self.assertRaises(PermissionError):
                _verify_helper_integrity(p, require_root_owner=False)

            # Symlink must be rejected
            p.chmod(0o755)
            link = Path(tmp) / "link.py"
            link.symlink_to(p)
            with self.assertRaises(PermissionError):
                _verify_helper_integrity(link, require_root_owner=False)

    def test_gtk4_snapshot_and_fatal_warnings_markup_regression(self) -> None:
        if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
            self.skipTest("No graphical display available")

        repo_root = Path(__file__).resolve().parent.parent
        script = r"""
import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from datetime import datetime
from gi.repository import Adw, Gio, GLib, Gtk
from aexpack.models import (
    AuditReport, CleanupCategory, CleanupItem, PackageKind, PackageRecord,
    RevisionInfo, StorageBreakdown, UpdateItem
)
from aexpack.services.history_service import HistoryEntry, HistoryStats
from aexpack.services.settings_service import AEXPackSettings
from aexpack.ui.window import AEXPackWindow
from aexpack.ui.widgets.dry_run_dialog import DryRunDialog
from aexpack.ui.widgets.preferences_dialog import PreferencesDialog
from aexpack.ui.widgets.storage_bar import BarSegment, StorageBar

hostile = "AEXDeck — Local-First Control Deck for Ubuntu & Debian-Based Linux <v1> & 'test'"
pkg_apt = PackageRecord(
    id="apt:aexdeck",
    name="aexdeck",
    backend="apt",
    version="1.0",
    summary=hostile,
    kind=PackageKind.APP,
    is_held=True,
    revisions=[RevisionInfo("1.0", "1.0", True, 50_000_000)],
    storage=StorageBreakdown(active_bytes=50_000_000, obsolete_revisions_bytes=10_000_000, user_data_bytes=5_000_000),
    related_packages=["liba&b", "foo<bar>"],
)
pkg_snap = PackageRecord(
    id="snap:brave",
    name="brave",
    backend="snap",
    version="1.80",
    summary="Brave & Web Browser",
    kind=PackageKind.APP,
    is_running=True,
    revisions=[
        RevisionInfo("723", "1.80", True, 240_000_000),
        RevisionInfo("721", "1.79", False, 235_000_000, status="installed"),
    ],
    storage=StorageBreakdown(active_bytes=240_000_000, obsolete_revisions_bytes=235_000_000, user_data_bytes=12_000_000),
)
pkg_fp = PackageRecord(
    id="flatpak:org.mozilla.firefox/stable",
    name="org.mozilla.firefox",
    backend="flatpak",
    version="135.0",
    summary="Firefox & Privacy",
    kind=PackageKind.APP,
    revisions=[RevisionInfo("stable", "135.0", True, 250_000_000, status="user")],
    storage=StorageBreakdown(active_bytes=250_000_000, user_data_bytes=30_000_000),
)
item = CleanupItem(
    item_id="apt:autoremove:aexdeck",
    backend="apt",
    category=CleanupCategory.APT_AUTOREMOVE,
    title="aexdeck & helpers",
    subtitle=hostile,
    size_bytes=50_000_000,
    requires_root=True,
    target_ref={"apt_pkg": "aexdeck"},
)
upd = UpdateItem(
    id="apt:aexdeck",
    name="aexdeck",
    backend="apt",
    current_version="1.0 & old",
    target_version="2.0 & new",
    summary=hostile,
    download_bytes=12_000_000,
)
report = AuditReport(
    scanned_at=datetime.now(),
    packages=[pkg_snap, pkg_apt, pkg_fp],
    cleanup_items=[item],
    updates=[upd],
    running_snaps={"brave"},
)

app = Adw.Application(
    application_id="io.github.ardinal03.AEXPack.HardeningTest",
    flags=Gio.ApplicationFlags.NON_UNIQUE,
)
errors = []

def on_activate(a):
    try:
        css_errors = []
        prov = Gtk.CssProvider()
        prov.connect("parsing-error", lambda _p, sec, err: css_errors.append(err.message))
        prov.load_from_path("src/aexpack/ui/style.css")
        assert not css_errors, f"CSS errors: {css_errors}"

        win = AEXPackWindow(application=a, auto_scan=False)
        win._on_scan_complete(report)
        # Exercise PackageDetailPage across all 3 backends & unified headerbar pop
        for p in (pkg_snap, pkg_apt, pkg_fp):
            win._open_package_from_overview(p)
            assert win._header_title_stack.get_visible_child_name() == "detail"
        win._on_detail_back_clicked()
        assert win._header_title_stack.get_visible_child_name() == "search"

        # Exercise all 3 native Ubuntu themes live (system, dark, light)
        win._apply_theme("dark")
        win._apply_theme("light")
        win._apply_theme("system")

        # Exercise Packages view grid/list switcher and header search
        win._packages_view._list_btn.set_active(True)
        win._packages_view._grid_btn.set_active(True)
        win._header_search.set_text("brave")
        win._on_header_search_changed(win._header_search)
        win._on_header_stop_search(win._header_search)

        # Exercise Flatpak filter hide fallback when Flatpak packages disappear
        if win._packages_view._flatpak_filter_btn is not None:
            win._packages_view._flatpak_filter_btn.set_active(True)
            no_fp_report = AuditReport(scanned_at=datetime.now(), packages=[pkg_snap, pkg_apt])
            win._packages_view.update_report(no_fp_report)
            assert win._packages_view._filter_mode == "all"
        win._on_scan_complete(report)

        win._history_view.update_history(
            HistoryStats(1, 50_000_000, 1, 0, "2026-12-25T14:00:00"),
            [HistoryEntry("2026-12-25T14:00:00", hostile, 1, 0, 50_000_000, [hostile], [])],
        )
        plan = win._safety.build_cleanup_plan([item], trash_user_data=True, simulate_apt=False)
        _d = DryRunDialog(plan=plan, title=hostile, confirm_label="Clean", on_confirm=lambda *_: None)
        _p = PreferencesDialog(AEXPackSettings(), False, lambda *_: None, lambda: None)

        # Explicitly exercise pure-GTK4 Gtk.Snapshot on StorageBar & legend dots
        bar = StorageBar(height=16)
        bar.set_segments([BarSegment("Snap & APT", 100, "#38BDF8"), BarSegment("Other", 50, "#4F8CFF")])
        snap = Gtk.Snapshot.new()
        bar._track.do_snapshot(snap)

        # Present window before modal Adw.Dialogs, verify responsive min width, and quit on timer
        win.present()
        win._open_shortcuts_dialog()
        win._open_about_dialog()
        win._focus_package_search()
        def finish():
            try:
                min_w, _, _, _ = win.measure(Gtk.Orientation.HORIZONTAL, -1)
                if min_w > 820:
                    errors.append(f"Window min width too wide: {min_w}px")
            except Exception as exc:
                errors.append(str(exc))
            finally:
                win.close()
                a.quit()
            return False
        GLib.timeout_add(250, finish)
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        a.quit()

app.connect("activate", on_activate)
rc = app.run([])
assert rc == 0, f"app exited with {rc}"
assert not errors, f"Render errors: {errors}"
print("HARDENING_GTK4_WAYLAND_RENDER=OK")
"""
        env = os.environ.copy()
        env["PYTHONPATH"] = str(repo_root / "src")
        env["AEXPACK_REPO_ROOT"] = str(repo_root)
        env["G_DEBUG"] = "fatal-warnings"
        proc = subprocess.run(
            [sys.executable, "-c", script],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            f"GTK4 fatal-warnings test failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )
        self.assertIn("HARDENING_GTK4_WAYLAND_RENDER=OK", proc.stdout)
        self.assertNotIn("Gtk-WARNING", proc.stderr)
        self.assertNotIn("cairo.Context", proc.stderr)


if __name__ == "__main__":
    unittest.main()
