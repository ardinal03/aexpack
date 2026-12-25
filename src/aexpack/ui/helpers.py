"""Safe Libadwaita widget builders that prevent Pango markup injection and warnings."""

from __future__ import annotations

from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk


def esc(text: Optional[str]) -> str:
    """Escape arbitrary text for safe Pango markup rendering."""
    if not text:
        return ""
    return GLib.markup_escape_text(str(text))


def make_preferences_group(title: str = "", description: str = "") -> Adw.PreferencesGroup:
    group = Adw.PreferencesGroup()
    if title:
        group.set_title(esc(title))
    if description:
        group.set_description(esc(description))
    return group


def make_action_row(title: str, subtitle: str = "") -> Adw.ActionRow:
    row = Adw.ActionRow()
    row.set_use_markup(False)
    row.set_title(title or "")
    if subtitle:
        row.set_subtitle(subtitle)
    return row


def make_expander_row(title: str, subtitle: str = "") -> Adw.ExpanderRow:
    row = Adw.ExpanderRow()
    row.set_use_markup(False)
    row.set_title(title or "")
    if subtitle:
        row.set_subtitle(subtitle)
    return row


def make_switch_row(title: str, subtitle: str = "") -> Adw.SwitchRow:
    row = Adw.SwitchRow()
    row.set_use_markup(False)
    row.set_title(title or "")
    if subtitle:
        row.set_subtitle(subtitle)
    return row


def make_spin_row(
    title: str,
    subtitle: str = "",
    adjustment: Optional[Gtk.Adjustment] = None,
) -> Adw.SpinRow:
    row = Adw.SpinRow()
    row.set_use_markup(False)
    row.set_title(title or "")
    if subtitle:
        row.set_subtitle(subtitle)
    if adjustment is not None:
        row.set_adjustment(adjustment)
    return row


def make_combo_row(title: str, model: Gtk.StringList, subtitle: str = "") -> Adw.ComboRow:
    row = Adw.ComboRow()
    row.set_use_markup(False)
    row.set_title(title or "")
    if subtitle:
        row.set_subtitle(subtitle)
    row.set_model(model)
    return row
