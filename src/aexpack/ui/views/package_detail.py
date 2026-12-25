"""Detailed per-package storage breakdown and direct actions page."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from aexpack.i18n import _
from aexpack.models import PackageRecord, RevisionInfo, UpdateItem
from aexpack.ui.helpers import (
    backend_badge_class,
    make_action_row,
    make_preferences_group,
    make_switch_row,
)
from aexpack.ui.widgets.storage_bar import BarSegment, StorageBar
from aexpack.utils.formatting import format_bytes


class PackageDetailPage(Adw.NavigationPage):
    """Displays full storage breakdown, revisions, relations, and actions for one package."""

    def __init__(
        self,
        pkg: PackageRecord,
        pending_update: Optional[UpdateItem],
        on_remove_revisions: Callable[[PackageRecord, list[RevisionInfo]], None],
        on_uninstall: Callable[[PackageRecord, bool], None],
        on_update_package: Callable[[UpdateItem], None],
    ) -> None:
        super().__init__(title=pkg.name, tag=f"detail:{pkg.id}")
        self._pkg = pkg
        self._pending_update = pending_update
        self._on_remove_revisions = on_remove_revisions
        self._on_uninstall = on_uninstall
        self._on_update_package = on_update_package

        toolbar = Adw.ToolbarView()

        if pkg.is_running:
            running_banner = Adw.Banner(
                title=_("Running Snap — close before updating or uninstalling")
            )
            running_banner.set_revealed(True)
            toolbar.add_top_bar(running_banner)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(820)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)

        # Clean Header Card with Info Strip
        header_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        header_box.add_css_class("card")
        header_box.add_css_class("aex-hero-card")

        hero_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)

        hero_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hero_body.set_hexpand(True)
        hero_body.set_valign(Gtk.Align.CENTER)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=pkg.name)
        name_lbl.add_css_class("title-1")
        name_lbl.set_xalign(0)
        name_lbl.set_wrap(True)
        title_row.append(name_lbl)

        backend_badge = Gtk.Label(label=pkg.backend.upper())
        backend_badge.add_css_class("aex-badge")
        backend_badge.add_css_class(backend_badge_class(pkg.backend))
        backend_badge.set_valign(Gtk.Align.CENTER)
        title_row.append(backend_badge)

        if pkg.is_orphaned:
            orb = Gtk.Label(label=_("Unused / Orphaned"))
            orb.add_css_class("aex-badge")
            orb.add_css_class("aex-badge-warn")
            orb.set_valign(Gtk.Align.CENTER)
            title_row.append(orb)

        if pkg.is_running:
            run_b = Gtk.Label(label=_("Running"))
            run_b.add_css_class("aex-badge")
            run_b.add_css_class("aex-badge-warn")
            run_b.set_valign(Gtk.Align.CENTER)
            title_row.append(run_b)

        if pkg.is_held:
            held_b = Gtk.Label(label=_("Held"))
            held_b.add_css_class("aex-badge")
            held_b.add_css_class("aex-badge-protected")
            held_b.set_valign(Gtk.Align.CENTER)
            title_row.append(held_b)

        if pkg.is_protected:
            prot = Gtk.Label(label=_("Protected"))
            prot.add_css_class("aex-badge")
            prot.add_css_class("aex-badge-protected")
            prot.set_valign(Gtk.Align.CENTER)
            title_row.append(prot)

        hero_body.append(title_row)

        if pkg.summary:
            sum_lbl = Gtk.Label(label=pkg.summary)
            sum_lbl.set_xalign(0)
            sum_lbl.set_wrap(True)
            sum_lbl.add_css_class("dim-label")
            hero_body.append(sum_lbl)

        hero_top.append(hero_body)

        if pending_update is not None:
            quick_upd = Gtk.Button(label=_("Update"))
            quick_upd.set_valign(Gtk.Align.CENTER)
            quick_upd.add_css_class("suggested-action")
            quick_upd.connect("clicked", lambda *_: self._on_update_package(pending_update))
            hero_top.append(quick_upd)

        header_box.append(hero_top)
        header_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # App Center-style 4-column info strip
        info_strip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        info_strip.set_homogeneous(False)
        info_items = [
            (_("Version"), pkg.version or "?"),
            (_("Source"), pkg.channel or pkg.backend.upper()),
            (_("Total Size"), format_bytes(pkg.storage.total_bytes)),
            (_("Install"), pkg.install_reason),
        ]
        if pkg.base_snap:
            info_items.append((_("Base"), pkg.base_snap))

        for idx, (k, v) in enumerate(info_items):
            if idx > 0:
                sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
                sep.set_margin_top(2)
                sep.set_margin_bottom(2)
                info_strip.append(sep)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            col.set_hexpand(True)
            col.set_halign(Gtk.Align.CENTER)
            k_lbl = Gtk.Label(label=k)
            k_lbl.add_css_class("dim-label")
            k_lbl.add_css_class("caption")
            v_lbl = Gtk.Label(label=v)
            v_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            v_lbl.set_max_width_chars(20)
            v_lbl.add_css_class("heading")
            v_lbl.add_css_class("aex-mono")
            col.append(k_lbl)
            col.append(v_lbl)
            info_strip.append(col)

        header_box.append(info_strip)
        root.append(header_box)

        # Storage breakdown section with visual bar
        storage_group = make_preferences_group(
            title=_("Storage Breakdown"),
            description=_("Itemized disk footprint for this package across active binaries, obsolete copies, and data."),
        )
        bar_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bar_wrap.add_css_class("card")
        bar_pad = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        bar_pad.set_margin_top(14)
        bar_pad.set_margin_bottom(14)
        bar_pad.set_margin_start(16)
        bar_pad.set_margin_end(16)
        bar = StorageBar(height=16)
        user_seg_lbl = _("User Data (~/.var/app)") if pkg.backend == "flatpak" else _("User Data (~/snap)")
        bar.set_segments(
            [
                BarSegment(_("Active Package"), pkg.storage.active_bytes, "#4F8CFF"),
                BarSegment(_("Obsolete Revisions"), pkg.storage.obsolete_revisions_bytes, "#F59E0B"),
                BarSegment(user_seg_lbl, pkg.storage.user_data_bytes, "#10B981"),
                BarSegment(_("System Data (/var/snap)"), pkg.storage.system_data_bytes, "#8B5CF6"),
            ]
        )
        bar_pad.append(bar)
        bar_wrap.append(bar_pad)
        storage_group.add(bar_wrap)

        storage_group.add(
            self._info_row(_("Active Package"), _("Installed package / active revision"), format_bytes(pkg.storage.active_bytes))
        )

        if pkg.backend == "snap":
            storage_group.add(
                self._info_row(
                    _("Obsolete Revisions"),
                    _("{count} disabled revision(s) on disk").format(count=len(pkg.obsolete_revisions)),
                    format_bytes(pkg.storage.obsolete_revisions_bytes),
                )
            )

        if pkg.backend in ("snap", "flatpak"):
            missing_dir_msg = (
                _("No ~/.var/app directory found") if pkg.backend == "flatpak" else _("No ~/snap directory found")
            )
            user_row = self._info_row(
                _("User Data"),
                pkg.user_data_path or missing_dir_msg,
                format_bytes(pkg.storage.user_data_bytes),
            )
            if pkg.user_data_path:
                open_btn = Gtk.Button(icon_name="folder-open-symbolic", tooltip_text=_("Open folder"))
                open_btn.set_valign(Gtk.Align.CENTER)
                open_btn.add_css_class("flat")
                open_btn.connect("clicked", lambda *_, p=pkg.user_data_path: self._open_folder(p))
                user_row.add_suffix(open_btn)
            storage_group.add(user_row)

        if pkg.backend == "snap":
            sys_sub = pkg.system_data_path or _("No /var/snap directory found")
            if pkg.storage.system_data_partial:
                sys_sub += " (" + _("partial — contains root-only subdirs") + ")"
            storage_group.add(
                self._info_row(_("System Data"), sys_sub, format_bytes(pkg.storage.system_data_bytes))
            )

        root.append(storage_group)

        # Revisions list (Snap)
        if pkg.backend == "snap" and pkg.revisions:
            rev_group = make_preferences_group(title=_("Installed Revisions"))
            if pkg.has_obsolete_revisions:
                clean_all_btn = Gtk.Button(label=_("Remove All Obsolete"))
                clean_all_btn.add_css_class("destructive-action")
                clean_all_btn.connect(
                    "clicked", lambda *_: self._on_remove_revisions(pkg, list(pkg.obsolete_revisions))
                )
                rev_group.set_header_suffix(clean_all_btn)

            for rev in pkg.revisions:
                rev_row = make_action_row(
                    title=_("Revision {rev} ({ver})").format(rev=rev.revision, ver=rev.version or "?"),
                    subtitle=_("Active revision") if rev.active else _("Disabled revision (reclaimable)"),
                )
                sz = Gtk.Label(label=format_bytes(rev.size_bytes))
                sz.add_css_class("dim-label")
                sz.set_valign(Gtk.Align.CENTER)
                rev_row.add_suffix(sz)

                if rev.active:
                    act_badge = Gtk.Label(label=_("Active"))
                    act_badge.add_css_class("aex-badge")
                    act_badge.add_css_class("aex-badge-apt")
                    act_badge.set_valign(Gtk.Align.CENTER)
                    rev_row.add_suffix(act_badge)
                else:
                    rm_btn = Gtk.Button(label=_("Remove"))
                    rm_btn.set_valign(Gtk.Align.CENTER)
                    rm_btn.add_css_class("destructive-action")
                    rm_btn.connect("clicked", lambda *_, r=rev: self._on_remove_revisions(pkg, [r]))
                    rev_row.add_suffix(rm_btn)

                rev_group.add(rev_row)
            root.append(rev_group)

        # Related bases / dependencies
        if pkg.related_packages:
            rel_group = make_preferences_group(
                title=_("Related Bases & Dependencies"),
                description=", ".join(pkg.related_packages[:24])
                + ("..." if len(pkg.related_packages) > 24 else ""),
            )
            root.append(rel_group)

        # Actions section
        actions_group = make_preferences_group(title=_("Package Actions"))

        if pending_update is not None:
            upd_row = make_action_row(
                title=_("Update Available"),
                subtitle=f"{pending_update.current_version} → {pending_update.target_version}",
            )
            upd_btn = Gtk.Button(label=_("Update"))
            upd_btn.add_css_class("suggested-action")
            upd_btn.set_valign(Gtk.Align.CENTER)
            upd_btn.connect("clicked", lambda *_: self._on_update_package(pending_update))
            upd_row.add_suffix(upd_btn)
            actions_group.add(upd_row)

        purge_subtitle = (
            _("Also move ~/snap data to Trash and skip automatic Snap snapshot")
            if pkg.backend == "snap"
            else _("Also move ~/.var/app user data to Trash")
            if pkg.backend == "flatpak"
            else _("Remove system configuration files along with the package")
        )
        purge_row = make_switch_row(
            title=_("Purge Configuration / Data on Uninstall"),
            subtitle=purge_subtitle,
        )
        purge_row.set_sensitive(not pkg.is_protected)
        actions_group.add(purge_row)

        uninstall_row = make_action_row(
            title=_("Uninstall Package"),
            subtitle=pkg.protection_reason
            if pkg.is_protected
            else _("Opens dry-run preview before removing '{name}'").format(name=pkg.name),
        )
        uninst_btn = Gtk.Button(label=_("Uninstall..."))
        uninst_btn.add_css_class("destructive-action")
        uninst_btn.set_valign(Gtk.Align.CENTER)
        uninst_btn.set_sensitive(not pkg.is_protected)
        uninst_btn.connect("clicked", lambda *_: self._on_uninstall(pkg, purge_row.get_active()))
        uninstall_row.add_suffix(uninst_btn)
        actions_group.add(uninstall_row)

        root.append(actions_group)

        clamp.set_child(root)
        scroll.set_child(clamp)
        toolbar.set_content(scroll)
        self.set_child(toolbar)

    @property
    def package(self) -> PackageRecord:
        return self._pkg

    @staticmethod
    def _info_row(title: str, subtitle: str, value_text: str) -> Adw.ActionRow:
        row = make_action_row(title=title, subtitle=subtitle)
        val = Gtk.Label(label=value_text)
        val.add_css_class("heading")
        val.add_css_class("aex-mono")
        val.set_valign(Gtk.Align.CENTER)
        row.add_suffix(val)
        return row

    @staticmethod
    def _open_folder(path: str) -> None:
        target = Path(path)
        if not target.is_dir() or target.is_symlink():
            return
        try:
            subprocess.Popen(["xdg-open", str(target.resolve())])
        except OSError:
            pass
