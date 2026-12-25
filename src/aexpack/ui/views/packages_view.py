"""Unified Installed Packages view (Snap + APT) with search, filters, sorting, and detail drill-down."""

from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from aexpack.i18n import _
from aexpack.models import AuditReport, PackageKind, PackageRecord, RevisionInfo, UpdateItem
from aexpack.ui.helpers import make_action_row
from aexpack.ui.views.package_detail import PackageDetailPage
from aexpack.utils.formatting import format_bytes

MAX_VISIBLE_ROWS = 200


class PackagesView(Adw.Bin):
    """Searchable, filterable list of Snap + APT packages with drill-down detail page."""

    def __init__(
        self,
        on_remove_revisions: Callable[[PackageRecord, list[RevisionInfo]], None],
        on_uninstall: Callable[[PackageRecord, bool], None],
        on_update_package: Callable[[UpdateItem], None],
    ) -> None:
        super().__init__()
        self._nav_view = Adw.NavigationView()
        self.set_child(self._nav_view)
        self._on_remove_revisions = on_remove_revisions
        self._on_uninstall = on_uninstall
        self._on_update_package = on_update_package

        self._report: Optional[AuditReport] = None
        self._filter_mode = "all"  # all | snap | apt | obsolete | orphan
        self._sort_mode = "size"  # size | reclaimable | name
        self._show_all = False

        root_page = Adw.NavigationPage(title=_("Installed Packages"), tag="packages-list")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Controls bar (search + filters + sort)
        controls = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        controls.set_margin_top(14)
        controls.set_margin_bottom(12)
        controls.set_margin_start(18)
        controls.set_margin_end(18)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._search_entry = Gtk.SearchEntry(placeholder_text=_("Search installed Snap & APT packages..."))
        self._search_entry.set_hexpand(True)
        self._search_entry.connect("search-changed", lambda *_: self._reset_and_render())
        top_row.append(self._search_entry)

        sort_model = Gtk.StringList.new([_("Sort: Largest"), _("Sort: Reclaimable"), _("Sort: Name")])
        self._sort_dropdown = Gtk.DropDown(model=sort_model)
        self._sort_dropdown.connect("notify::selected", self._on_sort_changed)
        top_row.append(self._sort_dropdown)
        controls.append(top_row)

        # Filter toggle buttons (wrapping FlowBox keeps window compact down to 768px)
        filter_box = Gtk.FlowBox()
        filter_box.set_selection_mode(Gtk.SelectionMode.NONE)
        filter_box.set_row_spacing(6)
        filter_box.set_column_spacing(6)
        filter_box.set_max_children_per_line(8)
        filter_box.set_homogeneous(False)
        filter_defs = [
            ("all", _("All")),
            ("manual", _("Manual / Apps")),
            ("snap", _("Snap")),
            ("apt", _("APT")),
            ("flatpak", _("Flatpak")),
            ("obsolete", _("Has Obsolete Revisions")),
            ("orphan", _("Unused / Orphaned")),
        ]
        first_btn: Optional[Gtk.ToggleButton] = None
        self._flatpak_filter_btn: Optional[Gtk.ToggleButton] = None
        for mode, label in filter_defs:
            btn = Gtk.ToggleButton(label=label)
            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            if mode == "flatpak":
                btn.set_visible(False)
                self._flatpak_filter_btn = btn
            btn.connect("toggled", self._on_filter_toggled, mode)
            filter_box.append(btn)

        controls.append(filter_box)

        self._count_label = Gtk.Label(label="")
        self._count_label.set_xalign(0)
        self._count_label.add_css_class("dim-label")
        self._count_label.add_css_class("caption")
        self._count_label.add_css_class("aex-mono")
        controls.append(self._count_label)
        outer.append(controls)

        outer.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(900)
        clamp.set_margin_top(14)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(18)
        clamp.set_margin_end(18)

        list_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._listbox.add_css_class("boxed-list")
        list_wrap.append(self._listbox)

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
        if self._flatpak_filter_btn is not None:
            self._flatpak_filter_btn.set_visible(len(report.flatpak_packages) > 0)
        self._nav_view.pop_to_tag("packages-list")
        self._reset_and_render()

    def _on_filter_toggled(self, btn: Gtk.ToggleButton, mode: str) -> None:
        if btn.get_active():
            self._filter_mode = mode
            self._reset_and_render()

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

    def _render_list(self) -> None:
        child = self._listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._listbox.remove(child)
            child = nxt

        if self._report is None:
            return

        query = self._search_entry.get_text().strip().lower()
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
            empty_row = make_action_row(
                title=_("No matching packages"),
                subtitle=_("Try adjusting your search query or filter."),
            )
            self._listbox.append(empty_row)
            return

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
            badge_cls = (
                "aex-badge-snap"
                if pkg.backend == "snap"
                else "aex-badge-flatpak"
                if pkg.backend == "flatpak"
                else "aex-badge-apt"
            )
            backend_badge.add_css_class(badge_cls)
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

    def open_package(self, pkg: PackageRecord) -> None:
        """Public drill-down entry point (used from Overview Top 5)."""
        self._nav_view.pop_to_tag("packages-list")
        self._open_detail(pkg)

    def focus_search(self) -> None:
        """Return to package list and focus search entry (Ctrl+F)."""
        self._nav_view.pop_to_tag("packages-list")
        self._search_entry.grab_focus()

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
