"""Native Libadwaita Preferences dialog for monitoring timer, notifications, and language."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from aexpack.i18n import _
from aexpack.services.settings_service import AEXPackSettings
from aexpack.ui.helpers import (
    make_action_row,
    make_combo_row,
    make_preferences_group,
    make_spin_row,
    make_switch_row,
)

THEME_OPTIONS = [
    ("system", "Follow System (Default)"),
    ("dark", "Dark"),
    ("light", "Light"),
]

LANG_OPTIONS = [
    ("auto", "System Default"),
    ("en", "English"),
    ("id", "Bahasa Indonesia"),
]


class PreferencesDialog(Adw.PreferencesDialog):
    """Configures optional systemd --user monitoring, desktop notifications, and UI language."""

    def __init__(
        self,
        settings: AEXPackSettings,
        timer_active: bool,
        on_save: Callable[[AEXPackSettings], None],
        on_test_notification: Callable[[], None],
    ) -> None:
        super().__init__()
        self._on_save = on_save
        self._on_test_notification = on_test_notification
        self.set_title(_("Preferences"))

        page = Adw.PreferencesPage(title=_("Preferences"), icon_name="emblem-system-symbolic")

        # Background Monitoring group
        mon_group = make_preferences_group(
            title=_("Background Monitoring"),
            description=_(
                "Optional lightweight systemd --user timer (zero root needed). Disabled by default."
            ),
        )

        self._notify_switch = make_switch_row(
            title=_("Enable Periodic Storage Check (systemd --user timer)"),
            subtitle=_(
                "Runs a lightweight headless check and sends a GNOME notification when reclaimable space exceeds the threshold"
            ),
        )
        self._notify_switch.set_active(settings.notify_enabled or timer_active)
        mon_group.add(self._notify_switch)

        thresh_adj = Gtk.Adjustment(
            value=float(settings.notify_threshold_mb),
            lower=50,
            upper=50000,
            step_increment=50,
            page_increment=250,
        )
        self._threshold_row = make_spin_row(
            title=_("Notification Threshold (MB)"),
            subtitle=_("Alert when reclaimable Snap/APT/Flatpak space reaches this size"),
            adjustment=thresh_adj,
        )
        mon_group.add(self._threshold_row)

        interval_adj = Gtk.Adjustment(
            value=float(settings.notify_interval_hours),
            lower=1,
            upper=168,
            step_increment=1,
            page_increment=6,
        )
        self._interval_row = make_spin_row(
            title=_("Check Interval (Hours)"),
            subtitle=_("How often the systemd user timer runs in the background"),
            adjustment=interval_adj,
        )
        mon_group.add(self._interval_row)

        test_row = make_action_row(
            title=_("Desktop Notifications"),
            subtitle=_("Verify GNOME notification delivery right now"),
        )
        test_btn = Gtk.Button(label=_("Send Test Notification"))
        test_btn.set_valign(Gtk.Align.CENTER)
        test_btn.connect("clicked", lambda *_: self._on_test_notification())
        test_row.add_suffix(test_btn)
        mon_group.add(test_row)
        page.add(mon_group)

        # Interface & Appearance group
        ui_group = make_preferences_group(
            title=_("Appearance & Language"),
            description=_("Theme applies immediately; restart AEXPack after changing language."),
        )

        theme_model = Gtk.StringList.new([label for _code, label in THEME_OPTIONS])
        self._theme_row = make_combo_row(title=_("Visual Theme"), model=theme_model)
        theme_idx = next(
            (i for i, (code, _lbl) in enumerate(THEME_OPTIONS) if code == settings.theme), 0
        )
        self._theme_row.set_selected(theme_idx)
        ui_group.add(self._theme_row)

        lang_model = Gtk.StringList.new([label for _code, label in LANG_OPTIONS])
        self._lang_row = make_combo_row(title=_("Interface Language"), model=lang_model)
        current_idx = next(
            (i for i, (code, _lbl) in enumerate(LANG_OPTIONS) if code == settings.language), 0
        )
        self._lang_row.set_selected(current_idx)
        ui_group.add(self._lang_row)

        self._trash_default_switch = make_switch_row(
            title=_("Move orphaned user data to Trash by default"),
            subtitle=_("Applies to ~/snap and ~/.var/app orphaned folders"),
        )
        self._trash_default_switch.set_active(settings.trash_user_data_default)
        ui_group.add(self._trash_default_switch)

        save_row = make_action_row(
            title=_("Apply Changes"),
            subtitle=_("Saves preferences and updates the systemd --user timer"),
        )
        save_btn = Gtk.Button(label=_("Save Settings"))
        save_btn.add_css_class("suggested-action")
        save_btn.set_valign(Gtk.Align.CENTER)
        save_btn.connect("clicked", self._on_save_clicked)
        save_row.add_suffix(save_btn)
        ui_group.add(save_row)

        page.add(ui_group)
        self.add(page)

    def _on_save_clicked(self, _btn: Gtk.Button) -> None:
        theme_idx = self._theme_row.get_selected()
        theme_code = THEME_OPTIONS[theme_idx][0] if 0 <= theme_idx < len(THEME_OPTIONS) else "system"
        lang_idx = self._lang_row.get_selected()
        lang_code = LANG_OPTIONS[lang_idx][0] if 0 <= lang_idx < len(LANG_OPTIONS) else "auto"
        updated = AEXPackSettings(
            theme=theme_code,
            language=lang_code,
            notify_enabled=self._notify_switch.get_active(),
            notify_threshold_mb=int(self._threshold_row.get_value()),
            notify_interval_hours=int(self._interval_row.get_value()),
            trash_user_data_default=self._trash_default_switch.get_active(),
        )
        self._on_save(updated)
        self.close()
