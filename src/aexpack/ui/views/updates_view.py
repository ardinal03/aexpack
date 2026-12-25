"""Unified Updates view for Snap refreshes and APT upgrades."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from aexpack.i18n import _
from aexpack.models import AuditReport, UpdateItem
from aexpack.ui.helpers import make_action_row, make_preferences_group
from aexpack.utils.formatting import format_bytes


def _format_relative_time(dt: Optional[datetime]) -> str:
    if dt is None:
        return _("Unknown")
    delta = max(0, int((datetime.now() - dt).total_seconds()))
    if delta < 60:
        return _("just now")
    if delta < 3600:
        return _("{m}m ago").format(m=delta // 60)
    if delta < 86400:
        return _("{h}h ago").format(h=delta // 3600)
    return _("{d}d ago").format(d=delta // 86400)


class UpdatesView(Gtk.ScrolledWindow):
    """Lists available Snap and APT updates with single and batch upgrade triggers."""

    def __init__(
        self,
        on_check_apt_updates: Callable[[], None],
        on_update_single: Callable[[UpdateItem], None],
        on_update_all: Callable[[list[UpdateItem]], None],
    ) -> None:
        super().__init__()
        self._on_check_apt_updates = on_check_apt_updates
        self._on_update_single = on_update_single
        self._on_update_all = on_update_all
        self._current_updates: list[UpdateItem] = []

        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(860)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)

        self._root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)

        # Updates Summary Card
        header_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        header_card.add_css_class("card")
        header_card.add_css_class("aex-hero-card")

        summary_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        summary_box.set_hexpand(True)
        summary_box.set_valign(Gtk.Align.CENTER)

        self._summary_lbl = Gtk.Label(label=_("Checking updates..."))
        self._summary_lbl.add_css_class("title-3")
        self._summary_lbl.set_xalign(0)
        self._summary_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self._summary_lbl.set_width_chars(10)
        summary_box.append(self._summary_lbl)

        self._apt_refresh_lbl = Gtk.Label(label="")
        self._apt_refresh_lbl.add_css_class("dim-label")
        self._apt_refresh_lbl.add_css_class("caption")
        self._apt_refresh_lbl.set_xalign(0)
        self._apt_refresh_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self._apt_refresh_lbl.set_width_chars(10)
        summary_box.append(self._apt_refresh_lbl)

        actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions_box.set_valign(Gtk.Align.CENTER)

        check_apt_btn = Gtk.Button(label=_("Refresh APT Lists"))
        check_apt_btn.set_tooltip_text(_("Runs apt-get update via PolicyKit to fetch latest APT metadata"))
        check_apt_btn.set_valign(Gtk.Align.CENTER)
        check_apt_btn.connect("clicked", lambda *_: self._on_check_apt_updates())

        self._update_all_btn = Gtk.Button(label=_("Update All"))
        self._update_all_btn.add_css_class("suggested-action")
        self._update_all_btn.set_valign(Gtk.Align.CENTER)
        self._update_all_btn.set_sensitive(False)
        self._update_all_btn.connect("clicked", lambda *_: self._on_update_all(list(self._current_updates)))

        actions_box.append(check_apt_btn)
        actions_box.append(self._update_all_btn)

        header_card.append(summary_box)
        header_card.append(actions_box)
        self._root.append(header_card)

        self._list_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self._root.append(self._list_container)

        clamp.set_child(self._root)
        self.set_child(clamp)

    def update_report(self, report: AuditReport) -> None:
        self._current_updates = list(report.updates)
        self._apt_refresh_lbl.set_text(
            _("APT lists last refreshed: {when}").format(
                when=_format_relative_time(report.apt_lists_refreshed_at)
            )
        )

        child = self._list_container.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._list_container.remove(child)
            child = nxt

        count = len(self._current_updates)
        self._update_all_btn.set_sensitive(count > 0)

        if count == 0:
            self._summary_lbl.set_text(_("Everything is up to date"))
            status = Adw.StatusPage(
                icon_name="software-update-available-symbolic",
                title=_("No Pending Updates"),
                description=_(
                    "All installed Snap and APT packages match the latest known versions. "
                    "Click 'Refresh APT Lists' to check Ubuntu repositories."
                ),
            )
            self._list_container.append(status)
            return

        total_dl = sum(u.download_bytes or 0 for u in self._current_updates)
        self._summary_lbl.set_text(
            _("{count} update(s) available ({size} download)").format(
                count=count, size=format_bytes(total_dl)
            )
        )

        for backend, heading in (
            ("snap", _("Snap Refreshes")),
            ("apt", _("APT Upgrades")),
            ("flatpak", _("Flatpak Updates")),
        ):
            items = [u for u in self._current_updates if u.backend == backend]
            if not items:
                continue
            group = make_preferences_group(title=heading)
            for item in sorted(items, key=lambda u: u.name):
                row = make_action_row(
                    title=item.name,
                    subtitle=f"{item.current_version} → {item.target_version}",
                )
                if item.backend == "snap" and item.name in report.running_snaps:
                    run_b = Gtk.Label(label=_("Running"))
                    run_b.set_tooltip_text(_("Close this Snap app before updating to avoid snapd busy errors"))
                    run_b.add_css_class("aex-badge")
                    run_b.add_css_class("aex-badge-warn")
                    run_b.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(run_b)

                if item.download_bytes:
                    sz = Gtk.Label(label=format_bytes(item.download_bytes))
                    sz.add_css_class("dim-label")
                    sz.add_css_class("aex-mono")
                    sz.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(sz)

                btn = Gtk.Button(label=_("Update"))
                btn.add_css_class("suggested-action")
                btn.set_valign(Gtk.Align.CENTER)
                btn.connect("clicked", lambda *_, u=item: self._on_update_single(u))
                row.add_suffix(btn)
                group.add(row)
            self._list_container.append(group)
