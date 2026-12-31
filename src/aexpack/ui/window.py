"""Main Adw.ApplicationWindow with Adw.NavigationSplitView and async task orchestration."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
import sys
import threading
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango

from aexpack import APP_ID, APP_NAME, APP_VERSION
from aexpack.i18n import _
from aexpack.models import (
    AuditReport,
    CleanupCategory,
    CleanupItem,
    DryRunPlan,
    PackageRecord,
    PlannedAction,
    RevisionInfo,
    UpdateItem,
)
from aexpack.services.audit_service import AuditService
from aexpack.services.export_service import write_report
from aexpack.services.history_service import HistoryService
from aexpack.services.monitor_service import MonitorService, send_desktop_notification
from aexpack.services.privileged_client import PrivilegedClient
from aexpack.services.safety_engine import SafetyEngine
from aexpack.services.settings_service import AEXPackSettings, SettingsService
from aexpack.ui.views.cleanup_view import CleanupView
from aexpack.ui.views.history_view import HistoryView
from aexpack.ui.views.overview_view import OverviewView
from aexpack.ui.views.packages_view import PackagesView
from aexpack.ui.views.updates_view import UpdatesView
from aexpack.ui.widgets.dry_run_dialog import DryRunDialog
from aexpack.ui.widgets.preferences_dialog import PreferencesDialog
from aexpack.ui.widgets.progress_dialog import ProgressDialog
from aexpack.utils.formatting import format_bytes


class AEXPackWindow(Adw.ApplicationWindow):
    """Primary native GNOME Wayland window for AEXPack."""

    def __init__(self, application: Adw.Application, auto_scan: bool = True) -> None:
        super().__init__(application=application, title=APP_NAME)
        self.set_size_request(360, 294)
        self.set_default_size(1100, 740)

        self._executor = ThreadPoolExecutor(max_workers=2)
        self._safety = SafetyEngine()
        self._audit_service = AuditService(safety_engine=self._safety)
        self._priv_client = PrivilegedClient()
        self._settings_service = SettingsService()
        self._history_service = HistoryService()
        self._monitor_service = MonitorService(
            settings_service=self._settings_service,
            audit_service=self._audit_service,
        )
        self._report: Optional[AuditReport] = None
        self._current_page = "overview"
        self._active_detail_pkg: Optional[PackageRecord] = None
        self._last_scan_at: Optional[datetime] = None
        self._last_scan_failed = False
        self._status_timer_id: int = 0
        self._style_dark_handler_id: int = 0
        self._closing = False
        self._scan_running = False
        self._scan_queued = False
        self._op_running = False
        self._pending_orphan_baseline: Optional[set[str]] = None

        self.connect("close-request", self._on_close_request)

        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        self._split = Adw.NavigationSplitView()
        self._split.set_min_sidebar_width(210)
        self._split.set_max_sidebar_width(236)
        self._toast_overlay.set_child(self._split)

        # Sidebar
        sidebar_toolbar = Adw.ToolbarView()
        sidebar_toolbar.set_top_bar_style(Adw.ToolbarStyle.FLAT)
        sidebar_header = Adw.HeaderBar()
        sidebar_header.set_centering_policy(Adw.CenteringPolicy.LOOSE)
        sidebar_header.set_title_widget(Adw.WindowTitle(title=APP_NAME))
        sidebar_toolbar.add_top_bar(sidebar_header)

        self._sidebar_list = Gtk.ListBox()
        self._sidebar_list.add_css_class("navigation-sidebar")
        self._sidebar_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._sidebar_rows: dict[str, Gtk.ListBoxRow] = {}
        self._sidebar_badges: dict[str, Gtk.Label] = {}

        nav_items = [
            ("overview", _("Overview"), "go-home-symbolic", False),
            ("cleanup", _("Cleanup"), "user-trash-symbolic", True),
            ("packages", _("Packages"), "package-x-generic-symbolic", False),
            ("updates", _("Updates"), "software-updates-symbolic", True),
            ("history", _("History"), "document-open-recent-symbolic", False),
        ]
        for key, title, icon, has_counter in nav_items:
            row = Gtk.ListBoxRow()
            row._page_key = key  # type: ignore[attr-defined]
            row.add_css_class("aex-sidebar-row")
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(4)
            box.set_margin_end(4)

            icon_img = Gtk.Image.new_from_icon_name(icon)
            icon_img.set_pixel_size(16)
            icon_img.add_css_class("aex-sidebar-icon")
            box.append(icon_img)

            lbl = Gtk.Label(label=title)
            lbl.set_xalign(0)
            lbl.set_hexpand(True)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.add_css_class("aex-sidebar-label")
            box.append(lbl)

            if has_counter:
                counter = Gtk.Label(label="")
                counter.set_valign(Gtk.Align.CENTER)
                counter.set_visible(False)
                counter.add_css_class("aex-nav-count")
                box.append(counter)
                self._sidebar_badges[key] = counter

            row.set_child(box)
            self._sidebar_list.append(row)
            self._sidebar_rows[key] = row

        self._sidebar_list.connect("row-selected", self._on_sidebar_selected)

        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar_scroll.set_vexpand(True)
        sidebar_scroll.set_child(self._sidebar_list)
        sidebar_toolbar.set_content(sidebar_scroll)

        # Bottom utility menu at bottom of sidebar (Rescan + inline scan status + Menu, uniform with nav rows)
        sidebar_bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        sidebar_bottom.set_margin_top(6)
        sidebar_bottom.set_margin_bottom(6)
        sidebar_bottom.set_margin_start(6)
        sidebar_bottom.set_margin_end(6)

        self._refresh_btn = Gtk.Button(tooltip_text=_("Rescan system (Ctrl+R)"))
        self._refresh_btn.add_css_class("flat")
        self._refresh_btn.add_css_class("aex-sidebar-action-btn")
        rescan_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self._refresh_icon = Gtk.Image.new_from_icon_name("view-refresh-symbolic")
        self._refresh_icon.set_pixel_size(16)
        self._refresh_icon.add_css_class("aex-sidebar-icon")
        rescan_box.append(self._refresh_icon)
        self._spinner = Gtk.Spinner()
        self._spinner.set_size_request(16, 16)
        self._spinner.set_visible(False)
        rescan_box.append(self._spinner)
        self._refresh_label = Gtk.Label(label=_("Rescan"))
        self._refresh_label.set_xalign(0)
        self._refresh_label.set_hexpand(True)
        self._refresh_label.add_css_class("aex-sidebar-label")
        rescan_box.append(self._refresh_label)

        self._status_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._status_box.set_valign(Gtk.Align.CENTER)
        self._status_dot = Gtk.Box()
        self._status_dot.set_valign(Gtk.Align.CENTER)
        self._status_dot.set_halign(Gtk.Align.CENTER)
        self._status_dot.add_css_class("aex-status-dot")
        self._status_dot.add_css_class("aex-status-dot-idle")
        self._status_box.append(self._status_dot)

        self._status_label = Gtk.Label(label="")
        self._status_label.set_valign(Gtk.Align.CENTER)
        self._status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._status_label.add_css_class("aex-sidebar-status")
        self._status_box.append(self._status_label)
        self._status_box.set_visible(False)
        rescan_box.append(self._status_box)

        self._refresh_btn.set_child(rescan_box)
        self._refresh_btn.connect("clicked", lambda *_: self.trigger_scan())
        sidebar_bottom.append(self._refresh_btn)

        primary_menu = Gio.Menu()
        primary_menu.append(_("Export Audit Report…"), "win.export")
        primary_menu.append(_("Preferences"), "win.preferences")
        sec2 = Gio.Menu()
        sec2.append(_("Keyboard Shortcuts"), "win.shortcuts")
        sec2.append(_("About AEXPack"), "win.about")
        primary_menu.append_section(None, sec2)

        menu_btn = Gtk.MenuButton(
            menu_model=primary_menu,
            tooltip_text=_("Main Menu"),
        )
        menu_btn.set_direction(Gtk.ArrowType.UP)
        menu_btn.add_css_class("flat")
        menu_btn.add_css_class("aex-sidebar-action-btn")
        menu_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        menu_icon = Gtk.Image.new_from_icon_name("open-menu-symbolic")
        menu_icon.set_pixel_size(16)
        menu_icon.add_css_class("aex-sidebar-icon")
        menu_box.append(menu_icon)
        menu_lbl = Gtk.Label(label=_("Menu"))
        menu_lbl.set_xalign(0)
        menu_lbl.set_hexpand(True)
        menu_lbl.add_css_class("aex-sidebar-label")
        menu_box.append(menu_lbl)
        menu_btn.set_child(menu_box)
        sidebar_bottom.append(menu_btn)

        sidebar_toolbar.add_bottom_bar(sidebar_bottom)
        self._split.set_sidebar(Adw.NavigationPage(child=sidebar_toolbar, title=APP_NAME))

        # Main content area (clean flat native HeaderBar with integrated SearchBar, App Center style)
        content_toolbar = Adw.ToolbarView()
        content_toolbar.set_top_bar_style(Adw.ToolbarStyle.FLAT)
        self._content_header = Adw.HeaderBar()

        # Left control: Back button (shown only in Package Detail view)
        self._detail_back_btn = Gtk.Button(
            icon_name="go-previous-symbolic",
            tooltip_text=_("Back to Installed Packages"),
        )
        self._detail_back_btn.set_visible(False)
        self._detail_back_btn.connect("clicked", lambda *_: self._on_detail_back_clicked())
        self._content_header.pack_start(self._detail_back_btn)

        # Center stack: Global SearchBar (App Center style) vs Package Detail title+tags
        self._header_title_stack = Gtk.Stack()
        self._header_title_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._header_title_stack.set_transition_duration(120)
        self._header_title_stack.set_hhomogeneous(False)

        search_clamp = Adw.Clamp()
        search_clamp.set_maximum_size(460)
        search_clamp.set_tightening_threshold(240)
        search_clamp.set_hexpand(True)
        self._header_search = Gtk.SearchEntry(placeholder_text=_("Search packages…"))
        self._header_search.set_hexpand(True)
        self._header_search.add_css_class("aex-header-search")
        self._header_search.connect("search-changed", self._on_header_search_changed)
        self._header_search.connect("stop-search", self._on_header_stop_search)
        search_clamp.set_child(self._header_search)
        self._header_title_stack.add_named(search_clamp, "search")

        detail_title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        detail_title_box.set_halign(Gtk.Align.CENTER)
        detail_title_box.set_valign(Gtk.Align.CENTER)
        detail_title_box.add_css_class("aex-detail-header-title")

        self._detail_title_label = Gtk.Label(label="")
        self._detail_title_label.add_css_class("heading")
        self._detail_title_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._detail_title_label.set_max_width_chars(26)
        detail_title_box.append(self._detail_title_label)

        self._detail_backend_badge = Gtk.Label(label="")
        self._detail_backend_badge.set_valign(Gtk.Align.CENTER)
        self._detail_backend_badge.add_css_class("aex-badge")
        detail_title_box.append(self._detail_backend_badge)

        self._detail_status_badge = Gtk.Label(label="")
        self._detail_status_badge.set_valign(Gtk.Align.CENTER)
        self._detail_status_badge.set_visible(False)
        self._detail_status_badge.add_css_class("aex-badge")
        detail_title_box.append(self._detail_status_badge)

        self._header_title_stack.add_named(detail_title_box, "detail")
        self._header_title_stack.set_visible_child_name("search")
        self._content_header.set_title_widget(self._header_title_stack)

        content_toolbar.add_top_bar(self._content_header)

        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)

        self._overview_view = OverviewView(
            on_navigate=self.navigate_to,
            on_set_snap_retain=self._on_set_snap_retain,
            on_open_package=self._open_package_from_overview,
        )
        # Responsive breakpoints (Libadwaita applies the most specific matching breakpoint):
        # > 960sp: sidebar open + KPI 4x1
        # 761..960sp: sidebar open + KPI 2x2
        # <= 760sp: sidebar collapsed + KPI 2x2
        kpi_bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 960sp"))
        kpi_bp.add_setter(self._overview_view._cards_flow, "min-children-per-line", 2)
        kpi_bp.add_setter(self._overview_view._cards_flow, "max-children-per-line", 2)
        self.add_breakpoint(kpi_bp)

        compact_bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 760sp"))
        compact_bp.add_setter(self._split, "collapsed", True)
        compact_bp.add_setter(self._overview_view._cards_flow, "min-children-per-line", 2)
        compact_bp.add_setter(self._overview_view._cards_flow, "max-children-per-line", 2)
        self.add_breakpoint(compact_bp)
        self._cleanup_view = CleanupView(
            on_review_clean=self._on_review_clean,
            on_scan_protected_cache=self._on_scan_protected_cache,
        )
        self._packages_view = PackagesView(
            on_remove_revisions=self._on_remove_revisions,
            on_uninstall=self._on_uninstall_package,
            on_update_package=self._on_update_single,
            on_detail_changed=self._on_package_detail_changed,
        )
        self._updates_view = UpdatesView(
            on_check_apt_updates=self._on_check_apt_updates,
            on_update_single=self._on_update_single,
            on_update_all=self._on_update_all,
        )
        self._history_view = HistoryView(on_clear_history=self._on_clear_history)

        self._stack.add_named(self._overview_view, "overview")
        self._stack.add_named(self._cleanup_view, "cleanup")
        self._stack.add_named(self._packages_view, "packages")
        self._stack.add_named(self._updates_view, "updates")
        self._stack.add_named(self._history_view, "history")

        content_toolbar.set_content(self._stack)
        self._split.set_content(Adw.NavigationPage(child=content_toolbar, title=_("Overview")))

        self._install_window_actions()
        self._refresh_history_view()

        style_mgr = Adw.StyleManager.get_default()
        self._style_dark_handler_id = style_mgr.connect("notify::dark", self._on_style_dark_changed)
        self._apply_theme_and_defaults()
        self._sync_native_dark_class()

        self._sidebar_list.select_row(self._sidebar_rows["overview"])
        self._status_timer_id = GLib.timeout_add_seconds(30, self._refresh_scan_status)
        if auto_scan:
            self.trigger_scan()

    def _apply_theme_and_defaults(self) -> None:
        settings = self._settings_service.load()
        self._apply_theme(settings.theme)
        self._cleanup_view.set_trash_default(settings.trash_user_data_default)

    def _apply_theme(self, theme: str) -> None:
        style_mgr = Adw.StyleManager.get_default()
        if theme == "dark":
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        elif theme == "light":
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        else:
            style_mgr.set_color_scheme(Adw.ColorScheme.DEFAULT)
        self._sync_native_dark_class()

    def _on_style_dark_changed(self, *_args) -> None:
        self._sync_native_dark_class()

    def _sync_native_dark_class(self) -> None:
        if Adw.StyleManager.get_default().get_dark():
            self.add_css_class("aex-native-dark")
        else:
            self.remove_css_class("aex-native-dark")

    def _install_window_actions(self) -> None:
        action_map = {
            "rescan": lambda *_: self.trigger_scan(),
            "search": lambda *_: self._focus_package_search(),
            "preferences": lambda *_: self._open_preferences(),
            "export": lambda *_: self._open_export_dialog(),
            "shortcuts": lambda *_: self._open_shortcuts_dialog(),
            "about": lambda *_: self._open_about_dialog(),
            "nav-overview": lambda *_: self.navigate_to("overview"),
            "nav-cleanup": lambda *_: self.navigate_to("cleanup"),
            "nav-packages": lambda *_: self.navigate_to("packages"),
            "nav-updates": lambda *_: self.navigate_to("updates"),
            "nav-history": lambda *_: self.navigate_to("history"),
        }
        for name, handler in action_map.items():
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", handler)
            self.add_action(act)

    def _focus_package_search(self) -> None:
        self._packages_view.pop_detail()
        self._sync_header_mode()
        self._header_search.grab_focus()

    def _on_header_search_changed(self, entry: Gtk.SearchEntry) -> None:
        if self._closing:
            return
        query = entry.get_text()
        self._packages_view.set_search_query(query)
        if query.strip():
            self._packages_view.pop_detail()
            if self._current_page != "packages":
                self.navigate_to("packages")

    def _on_header_stop_search(self, entry: Gtk.SearchEntry) -> None:
        if entry.get_text():
            entry.set_text("")

    def _open_about_dialog(self) -> None:
        from aexpack.ui.helpers import esc

        about = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=APP_VERSION,
            developer_name="ardinal03",
            website="https://github.com/ardinal03/aexpack",
            issue_url="https://github.com/ardinal03/aexpack/issues",
            comments=esc(
                _(
                    "Local-First Package and Maintenance Deck for Ubuntu GNOME Wayland "
                    "(AEX Ecosystem — alongside AEXDeck and AEXTube)."
                )
            ),
            license_type=Gtk.License.GPL_3_0,
        )
        about.present(self)

    def _open_shortcuts_dialog(self) -> None:
        dlg = Adw.Dialog(title=_("Keyboard Shortcuts"))
        dlg.set_content_width(420)
        dlg.set_content_height(380)

        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(400)
        clamp.set_margin_top(16)
        clamp.set_margin_bottom(20)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        from aexpack.ui.helpers import make_action_row, make_preferences_group

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        gen_group = make_preferences_group(title=_("General"))
        for title, accel in (
            (_("Rescan System"), "Ctrl+R"),
            (_("Search Installed Packages"), "Ctrl+F"),
            (_("Export Audit Report"), "Ctrl+E"),
            (_("Preferences"), "Ctrl+,"),
            (_("Keyboard Shortcuts"), "Ctrl+?"),
        ):
            row = make_action_row(title=title)
            lbl = Gtk.Label(label=accel)
            lbl.add_css_class("aex-badge")
            lbl.add_css_class("aex-badge-protected")
            lbl.add_css_class("aex-mono")
            lbl.set_valign(Gtk.Align.CENTER)
            row.add_suffix(lbl)
            gen_group.add(row)
        box.append(gen_group)

        nav_group = make_preferences_group(title=_("Navigation"))
        for title, accel in (
            (_("Overview"), "Ctrl+1"),
            (_("Cleanup & Storage"), "Ctrl+2"),
            (_("Installed Packages"), "Ctrl+3"),
            (_("Updates"), "Ctrl+4"),
            (_("History"), "Ctrl+5"),
        ):
            row = make_action_row(title=title)
            lbl = Gtk.Label(label=accel)
            lbl.add_css_class("aex-badge")
            lbl.add_css_class("aex-badge-protected")
            lbl.add_css_class("aex-mono")
            lbl.set_valign(Gtk.Align.CENTER)
            row.add_suffix(lbl)
            nav_group.add(row)
        box.append(nav_group)

        clamp.set_child(box)
        scroll.set_child(clamp)
        tv.set_content(scroll)
        dlg.set_child(tv)
        dlg.present(self)

    def _on_close_request(self, _win: Gtk.Window) -> bool:
        self._closing = True
        if self._status_timer_id:
            GLib.source_remove(self._status_timer_id)
            self._status_timer_id = 0
        if self._style_dark_handler_id:
            Adw.StyleManager.get_default().disconnect(self._style_dark_handler_id)
            self._style_dark_handler_id = 0
        self._executor.shutdown(wait=False, cancel_futures=True)
        return False

    def navigate_to(self, page_key: str) -> None:
        row = self._sidebar_rows.get(page_key)
        if row is not None:
            self._sidebar_list.select_row(row)

    def _on_sidebar_selected(self, _listbox: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        if row is None:
            return
        key = getattr(row, "_page_key", "overview")
        self._current_page = key
        self._stack.set_visible_child_name(key)
        self._sync_header_mode()
        self._split.set_show_content(True)

    def _on_package_detail_changed(self, pkg: Optional[PackageRecord]) -> None:
        self._active_detail_pkg = pkg
        self._sync_header_mode()

    def _on_detail_back_clicked(self) -> None:
        self._packages_view.pop_detail()

    def _sync_header_mode(self) -> None:
        in_detail = self._current_page == "packages" and self._active_detail_pkg is not None
        self._detail_back_btn.set_visible(in_detail)
        self._content_header.set_show_back_button(not in_detail)

        if in_detail and self._active_detail_pkg is not None:
            pkg = self._active_detail_pkg
            self._detail_title_label.set_text(pkg.name)

            self._detail_backend_badge.set_text(pkg.backend.upper())
            for cls in ("aex-badge-snap", "aex-badge-apt", "aex-badge-flatpak"):
                self._detail_backend_badge.remove_css_class(cls)
            backend_cls = (
                "aex-badge-snap"
                if pkg.backend == "snap"
                else "aex-badge-flatpak"
                if pkg.backend == "flatpak"
                else "aex-badge-apt"
            )
            self._detail_backend_badge.add_css_class(backend_cls)

            for cls in ("aex-badge-warn", "aex-badge-protected"):
                self._detail_status_badge.remove_css_class(cls)
            if pkg.is_running:
                self._detail_status_badge.set_text(_("Running"))
                self._detail_status_badge.add_css_class("aex-badge-warn")
                self._detail_status_badge.set_visible(True)
            elif pkg.is_protected:
                self._detail_status_badge.set_text(_("Protected"))
                self._detail_status_badge.add_css_class("aex-badge-protected")
                self._detail_status_badge.set_visible(True)
            elif pkg.is_held:
                self._detail_status_badge.set_text(_("Held"))
                self._detail_status_badge.add_css_class("aex-badge-protected")
                self._detail_status_badge.set_visible(True)
            else:
                self._detail_status_badge.set_visible(False)

            self._header_title_stack.set_visible_child_name("detail")
        else:
            self._header_title_stack.set_visible_child_name("search")

    def _update_sidebar_metadata(self, report: AuditReport) -> None:
        cleanup_badge = self._sidebar_badges.get("cleanup")
        if cleanup_badge is not None:
            reclaimable = report.total_reclaimable_bytes
            cleanup_badge.set_text(format_bytes(reclaimable))
            cleanup_badge.set_visible(reclaimable > 0)

        updates_badge = self._sidebar_badges.get("updates")
        if updates_badge is not None:
            total_updates = len(report.updates)
            updates_badge.set_text(str(total_updates))
            updates_badge.set_visible(total_updates > 0)

    def _refresh_scan_status(self) -> bool:
        if self._closing:
            return False

        for cls in (
            "aex-status-dot-idle",
            "aex-status-dot-scanning",
            "aex-status-dot-ok",
            "aex-status-dot-warn",
        ):
            self._status_dot.remove_css_class(cls)

        if self._scan_running or self._op_running:
            self._status_box.set_visible(False)
            self._refresh_btn.set_tooltip_text(_("Scanning…"))
            return True

        if self._last_scan_failed:
            self._status_dot.add_css_class("aex-status-dot-warn")
            self._status_label.set_text(_("Scan failed"))
            self._status_box.set_visible(True)
            self._refresh_btn.set_tooltip_text(_("Scan failed"))
            return True

        if self._last_scan_at is None:
            self._status_box.set_visible(False)
            self._refresh_btn.set_tooltip_text(_("Rescan system (Ctrl+R)"))
            return True

        has_attention = bool(
            self._report is not None
            and (
                self._report.warnings
                or self._report.apt_broken_packages
                or self._report.apt_held_packages
                or self._report.snap_held_packages
            )
        )
        when = self._format_relative_scan_time(self._last_scan_at)
        self._status_dot.add_css_class("aex-status-dot-warn" if has_attention else "aex-status-dot-ok")
        self._status_label.set_text(when)
        self._status_box.set_visible(True)
        self._refresh_btn.set_tooltip_text(
            f"{_('Rescan system (Ctrl+R)')} · {_('Scanned {when}').format(when=when)}"
        )
        return True

    @staticmethod
    def _format_relative_scan_time(dt: datetime) -> str:
        delta = max(0, int((datetime.now() - dt).total_seconds()))
        if delta < 60:
            return _("just now")
        if delta < 3600:
            return _("{m}m ago").format(m=delta // 60)
        if delta < 86400:
            return _("{h}h ago").format(h=delta // 3600)
        return _("{d}d ago").format(d=delta // 86400)

    def _set_busy(self, busy: bool) -> None:
        self._refresh_btn.set_sensitive(not busy)
        if busy:
            self._refresh_icon.set_visible(False)
            self._spinner.set_visible(True)
            self._spinner.start()
            self._refresh_label.set_text(_("Scanning…"))
        else:
            self._spinner.stop()
            self._spinner.set_visible(False)
            self._refresh_icon.set_visible(True)
            self._refresh_label.set_text(_("Rescan"))
        self._refresh_scan_status()
        self._sync_header_mode()

    def _show_toast(self, text: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast(title=text, timeout=4))

    def trigger_scan(self) -> None:
        if self._closing:
            return
        if self._scan_running:
            self._scan_queued = True
            return
        self._scan_running = True
        self._scan_queued = False
        self._set_busy(True)

        def _worker() -> None:
            try:
                report = self._audit_service.run_audit()
                GLib.idle_add(self._on_scan_complete, report)
            except Exception as exc:
                GLib.idle_add(self._on_scan_error, str(exc))

        threading.Thread(target=_worker, name="aexpack-scan", daemon=True).start()

    def _on_scan_complete(self, report: AuditReport) -> bool:
        self._scan_running = False
        if self._closing:
            return False
        self._report = report
        self._last_scan_at = report.scanned_at
        self._last_scan_failed = False
        self._overview_view.update_report(report)
        self._cleanup_view.update_report(report)
        self._packages_view.update_report(report)
        self._updates_view.update_report(report)
        self._update_sidebar_metadata(report)
        self._set_busy(False)

        if self._pending_orphan_baseline is not None:
            baseline = self._pending_orphan_baseline
            self._pending_orphan_baseline = None
            new_orphans = [
                i
                for i in report.cleanup_items
                if i.item_id not in baseline and self._is_orphan_category(i.category)
            ]
            if new_orphans:
                extra_bytes = sum(i.size_bytes or 0 for i in new_orphans)
                toast = Adw.Toast(
                    title=_("Uninstall left {n} newly orphaned item(s) ({size})").format(
                        n=len(new_orphans), size=format_bytes(extra_bytes)
                    ),
                    timeout=8,
                )
                toast.set_button_label(_("View in Cleanup"))
                toast.connect("button-clicked", lambda *_: self.navigate_to("cleanup"))
                self._toast_overlay.add_toast(toast)

        if self._scan_queued:
            self.trigger_scan()
        return False

    @staticmethod
    def _is_orphan_category(cat: CleanupCategory) -> bool:
        return cat in (
            CleanupCategory.APT_AUTOREMOVE,
            CleanupCategory.SNAP_ORPHAN_BASE_RUNTIME,
            CleanupCategory.SNAP_ORPHAN_USER_DATA,
            CleanupCategory.SNAP_ORPHAN_SYSTEM_DATA,
            CleanupCategory.FLATPAK_UNUSED_RUNTIMES,
            CleanupCategory.FLATPAK_ORPHAN_USER_DATA,
        )

    def _open_package_from_overview(self, pkg: PackageRecord) -> None:
        self.navigate_to("packages")
        self._packages_view.open_package(pkg)

    def _on_scan_error(self, message: str) -> bool:
        self._scan_running = False
        if self._closing:
            return False
        self._last_scan_failed = True
        self._set_busy(False)
        self._show_toast(_("Scan failed: {err}").format(err=message))
        if self._scan_queued:
            self.trigger_scan()
        return False

    def _on_scan_protected_cache(self) -> None:
        if self._closing or self._op_running:
            if self._op_running:
                self._show_toast(_("An operation is already in progress."))
            return
        self._op_running = True
        self._set_busy(True)

        def _worker() -> None:
            try:
                total_bytes, file_count = self._priv_client.probe_snap_cache()
                GLib.idle_add(self._on_protected_cache_scanned, total_bytes, file_count)
            except Exception as exc:
                GLib.idle_add(self._on_protected_cache_error, str(exc))

        self._executor.submit(_worker)

    def _on_protected_cache_scanned(self, total_bytes: int, file_count: int) -> bool:
        self._op_running = False
        if self._closing:
            return False
        self._set_busy(False)
        if self._report is not None:
            AuditService.apply_protected_cache_probe(self._report, total_bytes, file_count)
            self._overview_view.update_report(self._report)
            self._cleanup_view.update_report(self._report)
            self._update_sidebar_metadata(self._report)
            self._sync_header_mode()
        self._show_toast(
            _("Scanned /var/lib/snapd/cache: {size} ({count} files)").format(
                size=format_bytes(total_bytes), count=file_count
            )
        )
        return False

    def _on_protected_cache_error(self, message: str) -> bool:
        self._op_running = False
        if self._closing:
            return False
        self._set_busy(False)
        self._show_toast(_("Protected cache scan failed: {err}").format(err=message))
        return False

    def _on_review_clean(self, items: list[CleanupItem], trash_user_data: bool) -> None:
        plan = self._safety.build_cleanup_plan(items, trash_user_data=trash_user_data)
        dlg = DryRunDialog(
            plan=plan,
            title=_("Review Cleanup Plan"),
            confirm_label=_("Clean Now"),
            on_confirm=lambda p: self._execute_plan(p, _("Cleaning System Storage")),
            destructive=True,
        )
        dlg.present(self)

    def _on_remove_revisions(self, pkg: PackageRecord, revisions: list[RevisionInfo]) -> None:
        actions = [
            PlannedAction(
                action_type="snap_remove_revision",
                description=_("Remove disabled revision {name} (rev {rev})").format(
                    name=pkg.name, rev=r.revision
                ),
                target_ref={"snap": pkg.name, "revision": r.revision},
                estimated_bytes=r.size_bytes,
                requires_root=True,
            )
            for r in revisions
            if not r.active
        ]
        plan = DryRunPlan(privileged_actions=actions)
        dlg = DryRunDialog(
            plan=plan,
            title=_("Remove Obsolete Revisions"),
            confirm_label=_("Remove"),
            on_confirm=lambda p: self._execute_plan(p, _("Removing Obsolete Revisions")),
            destructive=True,
        )
        dlg.present(self)

    def _on_uninstall_package(self, pkg: PackageRecord, purge_data: bool) -> None:
        plan = self._safety.build_package_uninstall_plan(pkg, purge_data=purge_data, trash_user_data=True)

        def _confirm_uninstall(p: DryRunPlan) -> None:
            if self._report is not None:
                self._pending_orphan_baseline = {
                    i.item_id for i in self._report.cleanup_items if self._is_orphan_category(i.category)
                }
            self._execute_plan(p, _("Uninstalling {name}").format(name=pkg.name))

        dlg = DryRunDialog(
            plan=plan,
            title=_("Uninstall {name}").format(name=pkg.name),
            confirm_label=_("Uninstall"),
            on_confirm=_confirm_uninstall,
            destructive=True,
        )
        dlg.present(self)

    def _on_set_snap_retain(self, retain: int) -> None:
        action = PlannedAction(
            action_type="snap_set_retain",
            description=_("Set Snap system refresh.retain={n}").format(n=retain),
            target_ref={"retain": retain},
            estimated_bytes=0,
            requires_root=True,
        )
        plan = DryRunPlan(privileged_actions=[action])
        dlg = DryRunDialog(
            plan=plan,
            title=_("Update Snap Retention Policy"),
            confirm_label=_("Apply"),
            on_confirm=lambda p: self._execute_plan(p, _("Applying Snap Retention Policy")),
            destructive=False,
        )
        dlg.present(self)

    def _on_check_apt_updates(self) -> None:
        action = PlannedAction(
            action_type="apt_update_lists",
            description=_("Refresh APT repository package lists (apt-get update)"),
            target_ref={},
            estimated_bytes=0,
            requires_root=True,
        )
        self._execute_plan(DryRunPlan(privileged_actions=[action]), _("Refreshing APT Package Lists"))

    def _on_update_single(self, item: UpdateItem) -> None:
        self._on_update_all([item])

    def _on_update_all(self, items: list[UpdateItem]) -> None:
        actions: list[PlannedAction] = []
        snap_names = [u.name for u in items if u.backend == "snap"]
        apt_names = [u.name for u in items if u.backend == "apt"]
        flatpak_refs = [u.name for u in items if u.backend == "flatpak"]
        if snap_names:
            actions.append(
                PlannedAction(
                    action_type="snap_refresh",
                    description=_("Refresh {n} Snap package(s)").format(n=len(snap_names)),
                    target_ref={"names": snap_names},
                    estimated_bytes=0,
                    requires_root=True,
                )
            )
        if apt_names:
            actions.append(
                PlannedAction(
                    action_type="apt_upgrade",
                    description=_("Upgrade {n} APT package(s)").format(n=len(apt_names)),
                    target_ref={"packages": apt_names},
                    estimated_bytes=0,
                    requires_root=True,
                )
            )
        if flatpak_refs:
            actions.append(
                PlannedAction(
                    action_type="flatpak_update",
                    description=_("Update {n} Flatpak package(s)").format(n=len(flatpak_refs)),
                    target_ref={"refs": flatpak_refs},
                    estimated_bytes=0,
                    requires_root=True,
                )
            )
        plan = DryRunPlan(privileged_actions=actions)
        dlg = DryRunDialog(
            plan=plan,
            title=_("Confirm Package Updates"),
            confirm_label=_("Update Now"),
            on_confirm=lambda p: self._execute_plan(p, _("Updating Packages")),
            destructive=False,
        )
        dlg.present(self)

    def _execute_plan(self, plan: DryRunPlan, title: str) -> None:
        if self._closing:
            return
        if self._op_running:
            self._show_toast(_("An operation is already in progress."))
            return
        self._op_running = True
        progress_dlg = ProgressDialog(title=title)
        progress_dlg.present(self)

        def _worker() -> None:
            summary = self._priv_client.execute_plan(
                plan,
                on_event=lambda ev: GLib.idle_add(self._dispatch_progress_event, progress_dlg, ev),
            )
            GLib.idle_add(self._on_execution_finished, progress_dlg, title, summary)

        self._executor.submit(_worker)

    def _dispatch_progress_event(self, progress_dlg: ProgressDialog, ev) -> bool:
        if not self._closing:
            progress_dlg.handle_event(ev)
        return False

    def _on_execution_finished(self, progress_dlg: ProgressDialog, title: str, summary) -> bool:
        self._op_running = False
        if self._closing:
            return False
        progress_dlg.mark_finished(summary)
        self._history_service.record(
            title=title,
            succeeded=summary.succeeded,
            failed=summary.failed,
            reclaimed_bytes=summary.reclaimed_bytes,
            actions=summary.logs,
            errors=summary.errors,
        )
        self._refresh_history_view()
        self.trigger_scan()
        return False

    def _refresh_history_view(self) -> None:
        stats = self._history_service.get_stats()
        entries = self._history_service.list_entries()
        self._history_view.update_history(stats, entries)

    def _on_clear_history(self) -> None:
        self._history_service.clear()
        self._refresh_history_view()
        self._show_toast(_("Maintenance history cleared."))

    def _open_preferences(self) -> None:
        settings = self._settings_service.load()
        timer_active = self._monitor_service.is_timer_enabled()
        dlg = PreferencesDialog(
            settings=settings,
            timer_active=timer_active,
            on_save=self._on_save_preferences,
            on_test_notification=self._on_test_notification,
        )
        dlg.present(self)

    def _on_save_preferences(self, settings: AEXPackSettings) -> None:
        prev = self._settings_service.load()
        ok, msg = self._monitor_service.apply_settings(settings)
        self._apply_theme(settings.theme)
        self._cleanup_view.set_trash_default(settings.trash_user_data_default)

        if settings.language != prev.language:
            toast = Adw.Toast(
                title=_("Language updated — restart AEXPack to apply across all views."),
                timeout=8,
            )
            toast.set_button_label(_("Restart AEXPack"))
            toast.connect("button-clicked", lambda *_: self._restart_app())
            self._toast_overlay.add_toast(toast)
        else:
            self._show_toast(msg if ok else f"Warning: {msg}")

    def _restart_app(self) -> None:
        self._closing = True
        self._executor.shutdown(wait=False, cancel_futures=True)
        if os.environ.get("AEXPACK_DEV_MODE") == "1":
            os.execv(sys.executable, [sys.executable, "-m", "aexpack"])
        else:
            os.execvp(sys.argv[0], sys.argv)

    def _open_export_dialog(self) -> None:
        if self._report is None:
            self._show_toast(_("Wait for scan to finish before exporting."))
            return
        dialog = Gtk.FileDialog()
        dialog.set_title(_("Export Audit Report"))
        dialog.set_initial_name("aexpack-audit-report.md")
        md_filter = Gtk.FileFilter()
        md_filter.set_name(_("Markdown Report (*.md)"))
        md_filter.add_pattern("*.md")
        json_filter = Gtk.FileFilter()
        json_filter.set_name(_("JSON Report (*.json)"))
        json_filter.add_pattern("*.json")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(md_filter)
        filters.append(json_filter)
        dialog.set_filters(filters)
        dialog.save(self, None, self._on_export_saved)

    def _on_export_saved(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            gfile = dialog.save_finish(result)
        except Exception:
            return
        if gfile is None or self._report is None:
            return
        path = gfile.get_path()
        if not path:
            return
        try:
            write_report(self._report, path)
            self._show_toast(_("Exported audit report to {path}").format(path=path))
        except OSError as exc:
            self._show_toast(_("Export failed: {err}").format(err=exc))

    def _on_test_notification(self) -> None:
        sent = send_desktop_notification(
            _("AEXPack Storage Monitor"),
            _("Desktop notifications are working properly."),
        )
        self._show_toast(
            _("Test notification sent.") if sent else _("Could not send desktop notification.")
        )
