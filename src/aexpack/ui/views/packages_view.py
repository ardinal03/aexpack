"""Unified Installed Packages view (Snap + APT + Flatpak) with App Center card grid, list view, search, and filters."""

from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from aexpack.i18n import _
from aexpack.models import AuditReport, PackageKind, PackageRecord, RevisionInfo, UpdateItem
from aexpack.ui.helpers import backend_badge_class, make_action_row
from aexpack.ui.views.package_detail import PackageDetailPage
from aexpack.utils.formatting import format_bytes

MAX_VISIBLE_ROWS = 120


class PackagesView(Adw.Bin):
    """Searchable, filterable App Center card grid & list of installed packages with drill-down detail page."""

    def __init__(
        self,
        on_remove_revisions: Callable[[PackageRecord, list[RevisionInfo]], None],
        on_uninstall: Callable[[PackageRecord, bool], None],
        on_update_package: Callable[[UpdateItem], None],
        on_detail_changed: Optional[Callable[[Optional[PackageRecord]], None]] = None,
    ) -> None:
        super().__init__()
        self._nav_view = Adw.NavigationView()
        self.set_child(self._nav_view)
        self._on_remove_revisions = on_remove_revisions
        self._on_uninstall = on_uninstall
        self._on_update_package = on_update_package
        self._on_detail_changed = on_detail_changed
        self._nav_view.connect("notify::visible-page", self._on_visible_page_changed)

        self._report: Optional[AuditReport] = None
        self._filter_mode = "all"  # all | manual | snap | apt | flatpak | obsolete | orphan
        self._sort_mode = "size"  # size | reclaimable | name
        self._view_mode = "grid"  # grid | list
        self._search_query = ""
        self._show_all = False

        root_page = Adw.NavigationPage(title=_("Installed Packages"), tag="packages-list")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # 1. Dedicated Category Tab Bar (clean, separate from info/sort controls)
        tabs_clamp = Adw.Clamp()
        tabs_clamp.set_maximum_size(940)
        tabs_clamp.set_margin_top(4)
        tabs_clamp.set_margin_bottom(0)
        tabs_clamp.set_margin_start(20)
        tabs_clamp.set_margin_end(20)

        tab_scroll = Gtk.ScrolledWindow()
        tab_scroll.set_hexpand(True)
        tab_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        tab_scroll.set_propagate_natural_height(True)

        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        tab_box.add_css_class("aex-tab-bar")
        filter_defs = [
            ("all", _("All")),
            ("manual", _("Apps")),
            ("snap", _("Snap")),
            ("apt", _("APT")),
            ("flatpak", _("Flatpak")),
            ("obsolete", _("Obsolete")),
            ("orphan", _("Unused")),
        ]
        first_btn: Optional[Gtk.ToggleButton] = None
        self._all_filter_btn: Optional[Gtk.ToggleButton] = None
        self._flatpak_filter_btn: Optional[Gtk.ToggleButton] = None
        for mode, label in filter_defs:
            btn = Gtk.ToggleButton(label=label)
            btn.add_css_class("flat")
            btn.add_css_class("aex-filter-tab")
            if first_btn is None:
                first_btn = btn
                self._all_filter_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            if mode == "flatpak":
                btn.set_visible(False)
                self._flatpak_filter_btn = btn
            btn.connect("toggled", self._on_filter_toggled, mode)
            tab_box.append(btn)

        tab_scroll.set_child(tab_box)
        tabs_clamp.set_child(tab_scroll)
        outer.append(tabs_clamp)

        outer.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(940)
        clamp.set_margin_top(14)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)

        list_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        # 2. Separate Info & View Controls Bar (count left, Sort + Grid/List right — 100% native Ubuntu)
        info_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        self._count_label = Gtk.Label(label="")
        self._count_label.set_xalign(0)
        self._count_label.set_hexpand(True)
        self._count_label.set_valign(Gtk.Align.CENTER)
        self._count_label.add_css_class("dim-label")
        self._count_label.add_css_class("caption")
        self._count_label.add_css_class("aex-mono")
        info_bar.append(self._count_label)

        sort_model = Gtk.StringList.new([_("Sort: Largest"), _("Sort: Reclaimable"), _("Sort: Name")])
        self._sort_dropdown = Gtk.DropDown(model=sort_model)
        self._sort_dropdown.set_valign(Gtk.Align.CENTER)
        self._sort_dropdown.connect("notify::selected", self._on_sort_changed)
        info_bar.append(self._sort_dropdown)

        view_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        view_box.set_valign(Gtk.Align.CENTER)
        view_box.add_css_class("linked")
        self._grid_btn = Gtk.ToggleButton(
            icon_name="view-grid-symbolic",
            tooltip_text=_("Card grid view"),
        )
        self._grid_btn.set_active(True)
        self._grid_btn.connect("toggled", self._on_view_mode_toggled, "grid")

        self._list_btn = Gtk.ToggleButton(
            icon_name="view-list-symbolic",
            tooltip_text=_("Compact list view"),
        )
        self._list_btn.set_group(self._grid_btn)
        self._list_btn.connect("toggled", self._on_view_mode_toggled, "list")

        view_box.append(self._grid_btn)
        view_box.append(self._list_btn)
        info_bar.append(view_box)

        list_wrap.append(info_bar)

        self._grid_box = Gtk.FlowBox()
        self._grid_box.add_css_class("aex-card-grid")
        self._grid_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self._grid_box.set_homogeneous(True)
        self._grid_box.set_min_children_per_line(2)
        self._grid_box.set_max_children_per_line(2)
        self._grid_box.set_column_spacing(12)
        self._grid_box.set_row_spacing(12)
        list_wrap.append(self._grid_box)

        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._listbox.add_css_class("boxed-list")
        self._listbox.set_visible(False)
        list_wrap.append(self._listbox)

        self._empty_status = Adw.StatusPage(
            icon_name="system-search-symbolic",
            title=_("No matching packages"),
            description=_("Try adjusting your search query or filter."),
        )
        self._empty_status.set_visible(False)
        list_wrap.append(self._empty_status)

        self._show_more_btn = Gtk.Button(label=_("Show all matching packages"))
        self._show_more_btn.set_halign(Gtk.Align.CENTER)
        self._show_more_btn.set_visible(False)
        self._show_more_btn.connect("clicked", self._on_show_all)
        list_wrap.append(self._show_more_btn)

        clamp.set_child(list_wrap)
        scroll.set_child(clamp)
        outer.append(scroll)

        root_page.set_child(outer)
        self._nav_view.add(root_page)

    def update_report(self, report: AuditReport) -> None:
        self._report = report
        has_flatpak = len(report.flatpak_packages) > 0
        if self._flatpak_filter_btn is not None:
            self._flatpak_filter_btn.set_visible(has_flatpak)
        if not has_flatpak and self._filter_mode == "flatpak" and self._all_filter_btn is not None:
            self._all_filter_btn.set_active(True)
        self._nav_view.pop_to_tag("packages-list")
        self._reset_and_render()

    def _on_filter_toggled(self, btn: Gtk.ToggleButton, mode: str) -> None:
        if btn.get_active():
            self._filter_mode = mode
            self._reset_and_render()

    def _on_view_mode_toggled(self, btn: Gtk.ToggleButton, mode: str) -> None:
        if btn.get_active() and self._view_mode != mode:
            self._view_mode = mode
            self._render_list()

    def _on_sort_changed(self, dropdown: Gtk.DropDown, _pspec) -> None:
        idx = dropdown.get_selected()
        self._sort_mode = ("size", "reclaimable", "name")[idx]
        self._reset_and_render()

    def _on_show_all(self, _btn: Gtk.Button) -> None:
        self._show_all = True
        self._render_list()

    def _reset_and_render(self) -> None:
        self._show_all = False
        self._render_list()

    @staticmethod
    def _clear_container(container: Gtk.Widget) -> None:
        child = container.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            container.remove(child)  # type: ignore[attr-defined]
            child = nxt

    def _make_package_card(self, pkg: PackageRecord) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("card")
        btn.add_css_class("aex-card-btn")
        btn.add_css_class("aex-pkg-card")
        btn.connect("clicked", lambda *_, p=pkg: self._open_detail(p))

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        body.set_hexpand(True)
        body.set_valign(Gtk.Align.START)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=pkg.name)
        name_lbl.set_xalign(0)
        name_lbl.set_hexpand(True)
        name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        name_lbl.set_width_chars(8)
        name_lbl.add_css_class("heading")
        top.append(name_lbl)

        sz_lbl = Gtk.Label(label=format_bytes(pkg.storage.total_bytes))
        sz_lbl.set_valign(Gtk.Align.CENTER)
        sz_lbl.add_css_class("aex-mono")
        sz_lbl.add_css_class("caption")
        sz_lbl.add_css_class("aex-pkg-size")
        top.append(sz_lbl)
        body.append(top)

        desc_text = pkg.summary or pkg.version or ""
        if pkg.has_obsolete_revisions:
            desc_text = _("{n} obsolete revision(s) ({sz}) · {rest}").format(
                n=len(pkg.obsolete_revisions),
                sz=format_bytes(pkg.storage.obsolete_revisions_bytes),
                rest=desc_text,
            )
        desc_lbl = Gtk.Label(label=desc_text)
        desc_lbl.set_xalign(0)
        desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        desc_lbl.set_width_chars(8)
        desc_lbl.add_css_class("dim-label")
        desc_lbl.add_css_class("caption")
        body.append(desc_lbl)

        tags = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        tags.set_margin_top(2)

        b_tag = Gtk.Label(label=pkg.backend.upper())
        b_tag.add_css_class("aex-badge")
        b_tag.add_css_class(backend_badge_class(pkg.backend))
        tags.append(b_tag)

        if pkg.is_running:
            t = Gtk.Label(label=_("Running"))
            t.add_css_class("aex-badge")
            t.add_css_class("aex-badge-warn")
            tags.append(t)
        if pkg.is_held:
            t = Gtk.Label(label=_("Held"))
            t.add_css_class("aex-badge")
            t.add_css_class("aex-badge-protected")
            tags.append(t)
        if pkg.has_obsolete_revisions:
            t = Gtk.Label(label=_("Obsolete Revs"))
            t.add_css_class("aex-badge")
            t.add_css_class("aex-badge-warn")
            tags.append(t)
        elif pkg.is_orphaned:
            t = Gtk.Label(label=_("Unused"))
            t.add_css_class("aex-badge")
            t.add_css_class("aex-badge-warn")
            tags.append(t)

        body.append(tags)
        btn.set_child(body)
        return btn

    def _render_list(self) -> None:
        self._clear_container(self._grid_box)
        self._clear_container(self._listbox)

        if self._report is None:
            return

        query = self._search_query.strip().lower()
        filtered: list[PackageRecord] = []

        for pkg in self._report.packages:
            if self._filter_mode == "manual" and not (
                pkg.install_reason == "manual" or pkg.kind == PackageKind.APP
            ):
                continue
            if self._filter_mode == "snap" and pkg.backend != "snap":
                continue
            if self._filter_mode == "apt" and pkg.backend != "apt":
                continue
            if self._filter_mode == "flatpak" and pkg.backend != "flatpak":
                continue
            if self._filter_mode == "obsolete" and not pkg.has_obsolete_revisions:
                continue
            if self._filter_mode == "orphan" and not pkg.is_orphaned:
                continue
            if query and query not in pkg.name.lower() and query not in pkg.summary.lower():
                continue
            filtered.append(pkg)

        if self._sort_mode == "size":
            filtered.sort(key=lambda p: (-p.storage.total_bytes, p.name))
        elif self._sort_mode == "reclaimable":
            filtered.sort(key=lambda p: (-p.reclaimable_bytes, -p.storage.total_bytes, p.name))
        else:
            filtered.sort(key=lambda p: p.name)

        total_matched = len(filtered)
        display_list = filtered if self._show_all else filtered[:MAX_VISIBLE_ROWS]
        self._show_more_btn.set_visible(not self._show_all and total_matched > MAX_VISIBLE_ROWS)
        self._count_label.set_text(
            _("Showing {shown} of {total}").format(shown=len(display_list), total=total_matched)
        )

        if not display_list:
            self._grid_box.set_visible(False)
            self._listbox.set_visible(False)
            self._empty_status.set_visible(True)
            return

        self._empty_status.set_visible(False)

        if self._view_mode == "grid":
            self._listbox.set_visible(False)
            self._grid_box.set_visible(True)
            for pkg in display_list:
                self._grid_box.append(self._make_package_card(pkg))
                fb_child = self._grid_box.get_last_child()
                if fb_child is not None:
                    fb_child.set_focusable(False)
            return

        self._grid_box.set_visible(False)
        self._listbox.set_visible(True)
        for pkg in display_list:
            subtitle = pkg.summary or pkg.version
            if pkg.has_obsolete_revisions:
                subtitle = _("{n} obsolete revision(s) ({sz}) · {rest}").format(
                    n=len(pkg.obsolete_revisions),
                    sz=format_bytes(pkg.storage.obsolete_revisions_bytes),
                    rest=subtitle,
                )

            row = make_action_row(title=pkg.name, subtitle=subtitle)
            row.set_subtitle_lines(2)
            row.set_activatable(True)
            row.connect("activated", lambda *_, p=pkg: self._open_detail(p))

            backend_badge = Gtk.Label(label=pkg.backend.upper())
            backend_badge.add_css_class("aex-badge")
            backend_badge.add_css_class(backend_badge_class(pkg.backend))
            backend_badge.set_valign(Gtk.Align.CENTER)
            row.add_suffix(backend_badge)

            if pkg.is_running:
                run_badge = Gtk.Label(label=_("Running"))
                run_badge.add_css_class("aex-badge")
                run_badge.add_css_class("aex-badge-warn")
                run_badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(run_badge)

            if pkg.is_held:
                held_badge = Gtk.Label(label=_("Held"))
                held_badge.add_css_class("aex-badge")
                held_badge.add_css_class("aex-badge-protected")
                held_badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(held_badge)

            if pkg.has_obsolete_revisions:
                obs_badge = Gtk.Label(label=_("Obsolete Revs"))
                obs_badge.add_css_class("aex-badge")
                obs_badge.add_css_class("aex-badge-warn")
                obs_badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(obs_badge)
            elif pkg.is_orphaned:
                orb_badge = Gtk.Label(label=_("Unused"))
                orb_badge.add_css_class("aex-badge")
                orb_badge.add_css_class("aex-badge-warn")
                orb_badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(orb_badge)

            size_lbl = Gtk.Label(label=format_bytes(pkg.storage.total_bytes))
            size_lbl.add_css_class("dim-label")
            size_lbl.add_css_class("aex-mono")
            size_lbl.set_valign(Gtk.Align.CENTER)
            row.add_suffix(size_lbl)

            chevron = Gtk.Image.new_from_icon_name("go-next-symbolic")
            chevron.set_valign(Gtk.Align.CENTER)
            row.add_suffix(chevron)
            self._listbox.append(row)

    def set_search_query(self, query: str) -> None:
        """Update package search filter from the global headerbar search entry."""
        if query != self._search_query:
            self._search_query = query
            self._reset_and_render()

    def open_package(self, pkg: PackageRecord) -> None:
        """Public drill-down entry point (used from Overview Top Largest cards)."""
        self._nav_view.pop_to_tag("packages-list")
        self._open_detail(pkg)

    def focus_search(self) -> None:
        """Return to package list."""
        self._nav_view.pop_to_tag("packages-list")

    def pop_detail(self) -> bool:
        """Pop the currently visible package detail page back to the package list."""
        if isinstance(self._nav_view.get_visible_page(), PackageDetailPage):
            return bool(self._nav_view.pop())
        return False

    def current_detail_package(self) -> Optional[PackageRecord]:
        """Return the package currently shown in detail view, or None."""
        page = self._nav_view.get_visible_page()
        if isinstance(page, PackageDetailPage):
            return page.package
        return None

    def _on_visible_page_changed(self, *_args) -> None:
        if self._on_detail_changed is not None:
            self._on_detail_changed(self.current_detail_package())

    def _open_detail(self, pkg: PackageRecord) -> None:
        pending_update = None
        if self._report is not None:
            pending_update = next((u for u in self._report.updates if u.id == pkg.id), None)
        page = PackageDetailPage(
            pkg=pkg,
            pending_update=pending_update,
            on_remove_revisions=self._on_remove_revisions,
            on_uninstall=self._on_uninstall,
            on_update_package=self._on_update_package,
        )
        self._nav_view.push(page)
