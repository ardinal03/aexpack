"""Cleanup History & Reclaimed-Space Statistics view."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from aexpack.i18n import _
from aexpack.services.history_service import HistoryEntry, HistoryStats
from aexpack.ui.helpers import make_action_row, make_expander_row, make_preferences_group
from aexpack.utils.formatting import format_bytes


class HistoryView(Gtk.ScrolledWindow):
    """Displays cumulative reclaimed-space stats and expandable recent maintenance runs."""

    def __init__(self, on_clear_history: Callable[[], None]) -> None:
        super().__init__()
        self._on_clear_history = on_clear_history
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(880)
        clamp.set_margin_top(24)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)

        # Stats cards row
        cards = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        cards.set_homogeneous(True)
        self._reclaimed_val, c1 = self._make_card(_("Total Reclaimed (All-Time)"))
        self._runs_val, c2 = self._make_card(_("Maintenance Runs"))
        self._actions_val, c3 = self._make_card(_("Completed Actions"))
        for c in (c1, c2, c3):
            cards.append(c)
        root.append(cards)

        # Recent activity header + list
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lbl = Gtk.Label(label=_("Recent Activity"))
        lbl.add_css_class("heading")
        lbl.set_xalign(0)
        lbl.set_hexpand(True)

        self._clear_btn = Gtk.Button(label=_("Clear History"))
        self._clear_btn.add_css_class("destructive-action")
        self._clear_btn.set_sensitive(False)
        self._clear_btn.connect("clicked", lambda *_: self._on_clear_history())

        header_row.append(lbl)
        header_row.append(self._clear_btn)
        root.append(header_row)

        self._list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.append(self._list_box)

        clamp.set_child(root)
        self.set_child(clamp)

    @staticmethod
    def _make_card(title: str) -> tuple[Gtk.Label, Gtk.Box]:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.add_css_class("card")
        card.add_css_class("aex-metric-card")
        lbl = Gtk.Label(label=title)
        lbl.set_xalign(0)
        lbl.set_ellipsize(Pango.EllipsizeMode.END)
        lbl.set_width_chars(8)
        lbl.add_css_class("aex-metric-label")
        val = Gtk.Label(label="0")
        val.set_xalign(0)
        val.set_ellipsize(Pango.EllipsizeMode.END)
        val.add_css_class("aex-metric-value")
        card.append(lbl)
        card.append(val)
        return val, card

    def update_history(self, stats: HistoryStats, entries: list[HistoryEntry]) -> None:
        self._reclaimed_val.set_text(format_bytes(stats.total_reclaimed_bytes))
        self._runs_val.set_text(str(stats.total_runs))
        self._actions_val.set_text(str(stats.total_succeeded_actions))
        self._clear_btn.set_sensitive(len(entries) > 0)

        child = self._list_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._list_box.remove(child)
            child = nxt

        if not entries:
            status = Adw.StatusPage(
                icon_name="document-open-recent-symbolic",
                title=_("No Maintenance History Yet"),
                description=_(
                    "Executed cleanups, updates, and package removals will appear here with reclaimed-space stats."
                ),
            )
            self._list_box.append(status)
            return

        group = make_preferences_group()
        for entry in entries:
            ts = entry.timestamp.replace("T", " ")
            status_text = (
                _("{ok} succeeded").format(ok=entry.succeeded)
                if entry.failed == 0
                else _("{ok} succeeded, {err} failed").format(ok=entry.succeeded, err=entry.failed)
            )
            exp = make_expander_row(
                title=entry.title or _("Maintenance Run"),
                subtitle=f"{ts} · {status_text}",
            )

            if entry.reclaimed_bytes > 0:
                sz = Gtk.Label(label=format_bytes(entry.reclaimed_bytes))
                sz.add_css_class("aex-badge")
                sz.add_css_class("aex-badge-apt")
                sz.add_css_class("aex-mono")
                sz.set_valign(Gtk.Align.CENTER)
                exp.add_suffix(sz)

            if entry.failed > 0:
                err_badge = Gtk.Label(label=_("Errors"))
                err_badge.add_css_class("aex-badge")
                err_badge.add_css_class("aex-badge-danger")
                err_badge.set_valign(Gtk.Align.CENTER)
                exp.add_suffix(err_badge)

            for act in entry.actions:
                exp.add_row(make_action_row(title=act))
            for err in entry.errors:
                err_row = make_action_row(title=f"ERROR: {err}")
                err_row.add_css_class("error")
                exp.add_row(err_row)

            group.add(exp)
        self._list_box.append(group)
