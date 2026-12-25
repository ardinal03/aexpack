"""Application entry point for AEXPack (GUI + headless --audit-json mode)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aexpack import APP_ID, APP_VERSION


def _run_headless_audit() -> int:
    from aexpack.services.audit_service import AuditService

    report = AuditService().run_audit()
    payload = {
        "scanned_at": report.scanned_at.isoformat(),
        "snap_packages": len(report.snap_packages),
        "apt_packages": len(report.apt_packages),
        "flatpak_packages": len(report.flatpak_packages),
        "total_snap_bytes": report.total_snap_bytes,
        "total_apt_bytes": report.total_apt_bytes,
        "total_flatpak_bytes": report.total_flatpak_bytes,
        "total_reclaimable_bytes": report.total_reclaimable_bytes,
        "snap_reclaimable_bytes": report.reclaimable_by_backend("snap"),
        "apt_reclaimable_bytes": report.reclaimable_by_backend("apt"),
        "flatpak_reclaimable_bytes": report.reclaimable_by_backend("flatpak"),
        "snap_cache_scanned": report.snap_cache_scanned,
        "snap_refresh_retain": report.snap_refresh_retain,
        "cleanup_items": [
            {
                "id": item.item_id,
                "backend": item.backend,
                "category": item.category.value,
                "title": item.title,
                "size_bytes": item.size_bytes,
                "requires_privileged_scan": item.requires_privileged_scan,
                "supports_trash": item.supports_trash,
                "is_protected": item.is_protected,
            }
            for item in report.cleanup_items
        ],
        "updates_count": len(report.updates),
        "warnings": report.warnings,
    }
    print(json.dumps(payload, indent=2))
    return 0


def _run_threshold_check(threshold_mb: int | None, notify: bool) -> int:
    from aexpack.services.monitor_service import MonitorService

    res = MonitorService().check_threshold(threshold_mb=threshold_mb, notify=notify)
    print(
        json.dumps(
            {
                "reclaimable_bytes": res.reclaimable_bytes,
                "threshold_bytes": res.threshold_bytes,
                "exceeded": res.exceeded,
                "notified": res.notified,
                "summary": res.summary,
            },
            indent=2,
        )
    )
    return 0


def _run_gui(argv: list[str]) -> int:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gtk

    from aexpack.ui.window import AEXPackWindow

    class AEXPackApplication(Adw.Application):
        def __init__(self) -> None:
            super().__init__(application_id=APP_ID)
            self._css_loaded = False

        def do_startup(self) -> None:
            Adw.Application.do_startup(self)
            accels = {
                "win.rescan": ["<Primary>r"],
                "win.search": ["<Primary>f"],
                "win.preferences": ["<Primary>comma"],
                "win.export": ["<Primary>e"],
                "win.shortcuts": ["<Primary>question"],
                "win.nav-overview": ["<Primary>1"],
                "win.nav-cleanup": ["<Primary>2"],
                "win.nav-packages": ["<Primary>3"],
                "win.nav-updates": ["<Primary>4"],
                "win.nav-history": ["<Primary>5"],
            }
            for action_name, keys in accels.items():
                self.set_accels_for_action(action_name, keys)

        def do_activate(self) -> None:
            if not self._css_loaded:
                css_path = Path(__file__).resolve().parent / "ui" / "style.css"
                if css_path.is_file():
                    provider = Gtk.CssProvider()
                    provider.load_from_path(str(css_path))
                    display = Gdk.Display.get_default()
                    if display is not None:
                        Gtk.StyleContext.add_provider_for_display(
                            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
                        )
                self._css_loaded = True

            win = self.props.active_window
            if win is None:
                win = AEXPackWindow(application=self)
            win.present()

    app = AEXPackApplication()
    return app.run(argv)


def main(argv: list[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="aexpack", description="GNOME Wayland Package Manager")
    parser.add_argument("--version", action="version", version=f"aexpack {APP_VERSION}")
    parser.add_argument(
        "--audit-json",
        action="store_true",
        help="Run unprivileged read-only Snap & APT storage audit and output JSON",
    )
    parser.add_argument(
        "--check-threshold",
        action="store_true",
        help="Check reclaimable storage against configured threshold (used by systemd --user timer)",
    )
    parser.add_argument(
        "--threshold-mb",
        type=int,
        default=None,
        help="Override notification threshold in MB for --check-threshold",
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="Send a GNOME desktop notification when --check-threshold is exceeded",
    )
    known, remaining = parser.parse_known_args(args_list)

    if known.audit_json:
        return _run_headless_audit()
    if known.check_threshold:
        return _run_threshold_check(threshold_mb=known.threshold_mb, notify=known.notify)

    return _run_gui([sys.argv[0], *remaining])


if __name__ == "__main__":
    raise SystemExit(main())
