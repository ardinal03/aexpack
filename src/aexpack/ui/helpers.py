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


def _find_spinbutton(widget: Gtk.Widget) -> Optional[Gtk.SpinButton]:
    if isinstance(widget, Gtk.SpinButton):
        return widget
    child = widget.get_first_child()
    while child is not None:
        found = _find_spinbutton(child)
        if found is not None:
            return found
        child = child.get_next_sibling()
    return None


def _find_child_by_css_class(widget: Gtk.Widget, css_class: str) -> Optional[Gtk.Widget]:
    if css_class in widget.get_css_classes():
        return widget
    child = widget.get_first_child()
    while child is not None:
        found = _find_child_by_css_class(child, css_class)
        if found is not None:
            return found
        child = child.get_next_sibling()
    return None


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
    row.set_width_chars(4)
    row.set_max_width_chars(6)
    title_box = _find_child_by_css_class(row, "title")
    if title_box is not None:
        title_box.set_hexpand(True)
    sb = _find_spinbutton(row)
    if sb is not None:
        sb.set_hexpand(False)
        sb.set_halign(Gtk.Align.END)
        sb.set_valign(Gtk.Align.CENTER)
        sb.add_css_class("aex-spinbutton")
    return row


def make_combo_row(title: str, model: Gtk.StringList, subtitle: str = "") -> Adw.ComboRow:
    row = Adw.ComboRow()
    row.set_use_markup(False)
    row.set_title(title or "")
    if subtitle:
        row.set_subtitle(subtitle)
    row.set_model(model)
    return row


def backend_badge_class(backend: str) -> str:
    if backend == "snap":
        return "aex-badge-snap"
    if backend == "flatpak":
        return "aex-badge-flatpak"
    return "aex-badge-apt"
