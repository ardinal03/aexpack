"""Cleanup & Storage Audit view with categorized checklists and protected cache banner."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from aexpack.i18n import _
from aexpack.models import AuditReport, CleanupCategory, CleanupItem, RiskLevel
from aexpack.ui.helpers import make_action_row, make_expander_row, make_preferences_group
from aexpack.ui.widgets.storage_bar import BarSegment, StorageBar
from aexpack.utils.formatting import format_bytes

CATEGORY_META: list[tuple[CleanupCategory, str, str, str]] = [
    (
        CleanupCategory.SNAP_OLD_REVISIONS,
        _("Snap: Disabled / Obsolete Revisions"),
        _("Old inactive Snap revisions retained after upgrades"),
        "#38BDF8",
    ),
    (
        CleanupCategory.SNAP_CACHE,
        _("Snap: System Cache (/var/lib/snapd/cache)"),
        _("Cached Snap download blobs stored by snapd"),
        "#F59E0B",
    ),
    (
        CleanupCategory.SNAP_SNAPSHOTS,
        _("Snap: Saved Snapshots"),
        _("Archived user data snapshots managed by snapd"),
        "#8B5CF6",
    ),
    (
        CleanupCategory.SNAP_ORPHAN_USER_DATA,
        _("Snap: Orphaned User Data (~/snap)"),
        _("Leftover folders in your home directory from uninstalled Snaps"),
        "#10B981",
    ),
    (
        CleanupCategory.SNAP_ORPHAN_SYSTEM_DATA,
        _("Snap: Orphaned System Data (/var/snap)"),
        _("Leftover system directories from uninstalled Snaps"),
        "#059669",
    ),
    (
        CleanupCategory.SNAP_ORPHAN_BASE_RUNTIME,
        _("Snap: Unused Base & Runtime Snaps"),
        _("Base or content snaps with zero active consumers"),
        "#0284C7",
    ),
    (
        CleanupCategory.APT_AUTOREMOVE,
        _("APT: Unused Dependencies (autoremove)"),
        _("Auto-installed packages no longer required by any installed package"),
        "#4F8CFF",
    ),
    (
        CleanupCategory.APT_OLD_KERNELS,
        _("APT: Old Linux Kernels"),
        _("Superseded kernels (active running and newest kernels are always kept)"),
        "#2563EB",
    ),
    (
        CleanupCategory.APT_RESIDUAL_CONFIG,
        _("APT: Residual Configs (rc)"),
        _("Removed APT packages that left behind system configuration files"),
        "#82B6FF",
    ),
    (
        CleanupCategory.APT_CACHE,
        _("APT: Package Archive Cache"),
        _("Downloaded .deb installer archives in /var/cache/apt/archives"),
        "#EF4444",
    ),
    (
        CleanupCategory.FLATPAK_UNUSED_RUNTIMES,
        _("Flatpak: Unused Runtimes"),
        _("Flatpak runtimes no longer required by any installed application"),
        "#10B981",
    ),
    (
        CleanupCategory.FLATPAK_ORPHAN_USER_DATA,
        _("Flatpak: Orphaned User Data (~/.var/app)"),
        _("Leftover folders in ~/.var/app from uninstalled Flatpak apps"),
        "#34D399",
    ),
]


class CleanupView(Gtk.Box):
    """Categorized storage audit & safe batch cleanup screen."""

    def __init__(
        self,
        on_review_clean: Callable[[list[CleanupItem], bool], None],
        on_scan_protected_cache: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._on_review_clean = on_review_clean
        self._on_scan_protected_cache = on_scan_protected_cache
        self._items_by_id: dict[str, CleanupItem] = {}
        self._checks_by_id: dict[str, Gtk.CheckButton] = {}

        # Protected cache banner (shown when /var/lib/snapd/cache is 0700 and unscanned)
        self._protected_banner = Adw.Banner(
            title=_("Administrator permission is required to measure /var/lib/snapd/cache"),
            button_label=_("Scan Protected Cache"),
        )
        self._protected_banner.set_revealed(False)
        self._protected_banner.connect("button-clicked", lambda *_: self._on_scan_protected_cache())
        self.append(self._protected_banner)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(880)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)

        self._content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        clamp.set_child(self._content)
        scroll.set_child(clamp)
        self.append(scroll)

        # Breakdown bar card
        bar_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        bar_card.add_css_class("card")
        bar_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        bar_inner.set_margin_top(14)
        bar_inner.set_margin_bottom(14)
        bar_inner.set_margin_start(16)
        bar_inner.set_margin_end(16)

        bar_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar_title = Gtk.Label(label=_("Reclaimable Space by Category"))
        bar_title.add_css_class("heading")
        bar_title.set_xalign(0)
        bar_title.set_hexpand(True)

        select_safe_btn = Gtk.Button(label=_("Select Safe"))
        select_safe_btn.add_css_class("suggested-action")
        select_safe_btn.connect("clicked", lambda *_: self._select_safe_defaults())
        clear_sel_btn = Gtk.Button(label=_("Clear Selection"))
        clear_sel_btn.connect("clicked", lambda *_: self._set_all_selected(False))

        bar_header.append(bar_title)
        bar_header.append(select_safe_btn)
        bar_header.append(clear_sel_btn)
        bar_inner.append(bar_header)

        self._bar = StorageBar(height=16)
        bar_inner.append(self._bar)
        bar_card.append(bar_inner)
        self._content.append(bar_card)

        # Categories container
        self._categories_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._content.append(self._categories_box)

        # Sticky bottom action bar
        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        bottom.add_css_class("aex-bottom-bar")

        self._selection_label = Gtk.Label(label=_("0 items selected (0 B)"))
        self._selection_label.set_xalign(0)
        self._selection_label.set_valign(Gtk.Align.CENTER)
        self._selection_label.set_hexpand(True)
        self._selection_label.set_ellipsize(Pango.EllipsizeMode.END)
        self._selection_label.add_css_class("heading")
        self._selection_label.add_css_class("aex-mono")

        self._trash_check = Gtk.CheckButton(label=_("Move orphaned ~/snap to Trash"))
        self._trash_check.set_valign(Gtk.Align.CENTER)
        self._trash_check.set_active(True)

        self._clean_btn = Gtk.Button(label=_("Review & Clean..."))
        self._clean_btn.set_valign(Gtk.Align.CENTER)
        self._clean_btn.add_css_class("destructive-action")
        self._clean_btn.set_sensitive(False)
        self._clean_btn.connect("clicked", self._on_clean_clicked)

        bottom.append(self._selection_label)
        bottom.append(self._trash_check)
        bottom.append(self._clean_btn)
        self.append(bottom)

    def set_trash_default(self, enabled: bool) -> None:
        self._trash_check.set_active(bool(enabled))

    def update_report(self, report: AuditReport) -> None:
        self._protected_banner.set_revealed(not report.snap_cache_scanned)
        self._items_by_id.clear()
        self._checks_by_id.clear()

        child = self._categories_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._categories_box.remove(child)
            child = nxt

        if not report.cleanup_items:
            status = Adw.StatusPage(
                icon_name="object-select-symbolic",
                title=_("System Storage is Clean"),
                description=_("No obsolete Snap revisions, orphaned data, or unused APT packages were detected."),
            )
            self._categories_box.append(status)
            self._bar.set_segments([])
            self._update_selection_summary()
            return

        grouped: dict[CleanupCategory, list[CleanupItem]] = {}
        for item in report.cleanup_items:
            self._items_by_id[item.item_id] = item
            grouped.setdefault(item.category, []).append(item)

        bar_segments: list[BarSegment] = []

        for cat, title, desc, color in CATEGORY_META:
            items = grouped.get(cat)
            if not items:
                continue

            cat_bytes = sum(i.size_bytes or 0 for i in items)
            if cat_bytes > 0:
                bar_segments.append(BarSegment(title.split(": ", 1)[-1], cat_bytes, color))

            group = make_preferences_group()
            expander = make_expander_row(
                title=title,
                subtitle=_("{count} item(s) · {size} — {desc}").format(
                    count=len(items),
                    size=format_bytes(cat_bytes)
                    if not all(i.requires_privileged_scan for i in items)
                    else _("Protected"),
                    desc=desc,
                ),
            )
            expander.set_expanded(cat in (CleanupCategory.SNAP_OLD_REVISIONS, CleanupCategory.APT_CACHE))

            for item in items:
                row = make_action_row(title=item.title, subtitle=item.subtitle)
                check = Gtk.CheckButton()
                check.set_valign(Gtk.Align.CENTER)
                check.set_active(item.selected_by_default and not item.is_protected)
                check.set_sensitive(not item.is_protected)
                check.connect("toggled", lambda *_: self._update_selection_summary())
                self._checks_by_id[item.item_id] = check
                row.add_prefix(check)

                if item.is_protected:
                    badge = Gtk.Label(label=_("Protected"))
                    badge.add_css_class("aex-badge")
                    badge.add_css_class("aex-badge-protected")
                    badge.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(badge)
                elif item.supports_trash:
                    path_str = str(item.target_ref.get("path") or "")
                    if path_str:
                        open_btn = Gtk.Button(
                            icon_name="folder-open-symbolic",
                            tooltip_text=_("Inspect folder before cleaning"),
                        )
                        open_btn.set_valign(Gtk.Align.CENTER)
                        open_btn.add_css_class("flat")
                        open_btn.connect("clicked", lambda *_, p=path_str: self._open_folder(p))
                        row.add_suffix(open_btn)
                    badge = Gtk.Label(label=_("Trash"))
                    badge.add_css_class("aex-badge")
                    badge.add_css_class("aex-badge-apt")
                    badge.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(badge)
                elif item.risk_level == RiskLevel.CAUTION:
                    caution_tip = (
                        _("Contains saved backup data — review before forgetting")
                        if item.category == CleanupCategory.SNAP_SNAPSHOTS
                        else _("Unselected by default — review before removing")
                    )
                    badge = Gtk.Label(label=_("Review"))
                    badge.set_tooltip_text(caution_tip)
                    badge.add_css_class("aex-badge")
                    badge.add_css_class("aex-badge-warn")
                    badge.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(badge)

                sz_lbl = Gtk.Label(label=format_bytes(item.size_bytes))
                sz_lbl.add_css_class("dim-label")
                sz_lbl.add_css_class("aex-mono")
                sz_lbl.set_valign(Gtk.Align.CENTER)
                row.add_suffix(sz_lbl)
                expander.add_row(row)

            group.add(expander)
            self._categories_box.append(group)

        self._bar.set_segments(bar_segments)
        self._update_selection_summary()

    def _selected_items(self) -> list[CleanupItem]:
        return [
            self._items_by_id[item_id]
            for item_id, chk in self._checks_by_id.items()
            if chk.get_active() and item_id in self._items_by_id
        ]

    def _select_safe_defaults(self) -> None:
        for item_id, chk in self._checks_by_id.items():
            item = self._items_by_id[item_id]
            if not item.is_protected:
                chk.set_active(item.selected_by_default)
        self._update_selection_summary()

    def _set_all_selected(self, active: bool) -> None:
        for item_id, chk in self._checks_by_id.items():
            if not self._items_by_id[item_id].is_protected:
                chk.set_active(active)
        self._update_selection_summary()

    def _update_selection_summary(self) -> None:
        selected = self._selected_items()
        total_bytes = sum(i.size_bytes or 0 for i in selected)
        self._selection_label.set_text(
            _("{count} item(s) selected ({size})").format(
                count=len(selected), size=format_bytes(total_bytes)
            )
        )
        self._clean_btn.set_sensitive(len(selected) > 0)

    def _on_clean_clicked(self, _btn: Gtk.Button) -> None:
        selected = self._selected_items()
        if selected:
            self._on_review_clean(selected, self._trash_check.get_active())

    @staticmethod
    def _open_folder(path: str) -> None:
        target = Path(path)
        if not target.is_dir() or target.is_symlink():
            return
        try:
            subprocess.Popen(["xdg-open", str(target.resolve())])
        except OSError:
            pass
