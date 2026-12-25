"""Dry-run confirmation Adw.Dialog showing exact targets and reclaimable space."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from aexpack.i18n import _
from aexpack.models import DryRunPlan
from aexpack.ui.helpers import make_action_row, make_preferences_group
from aexpack.utils.formatting import format_bytes


class DryRunDialog(Adw.Dialog):
    """Presents an itemized preview before executing destructive or privileged actions."""

    def __init__(
        self,
        plan: DryRunPlan,
        title: str,
        confirm_label: str,
        on_confirm: Callable[[DryRunPlan], None],
        destructive: bool = True,
    ) -> None:
        super().__init__()
        self._plan = plan
        self._on_confirm = on_confirm

        self.set_title(title)
        self.set_content_width(540)
        self.set_content_height(460)

        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)

        cancel_btn = Gtk.Button(label=_("Cancel"))
        cancel_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel_btn)

        confirm_btn = Gtk.Button(label=confirm_label)
        confirm_btn.add_css_class("destructive-action" if destructive else "suggested-action")
        confirm_btn.set_sensitive(plan.total_actions > 0)
        confirm_btn.connect("clicked", self._on_confirm_clicked)
        header.pack_end(confirm_btn)
        toolbar_view.add_top_bar(header)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(520)
        clamp.set_margin_top(16)
        clamp.set_margin_bottom(20)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        # Summary header
        summary_group = make_preferences_group(title=_("Dry-Run Summary"))
        summary_row = make_action_row(
            title=_("{count} action(s) planned").format(count=plan.total_actions),
            subtitle=_("Estimated space to reclaim: {size}").format(
                size=format_bytes(plan.total_reclaimable_bytes)
            ),
        )
        if plan.requires_root:
            auth_lbl = Gtk.Label(label=_("Requires Admin"))
            auth_lbl.add_css_class("aex-badge")
            auth_lbl.add_css_class("aex-badge-warn")
            auth_lbl.set_valign(Gtk.Align.CENTER)
            summary_row.add_suffix(auth_lbl)
        summary_group.add(summary_row)
        content.append(summary_group)

        # Collateral reverse-dependency warnings (from read-only apt-get -s simulation)
        if plan.collateral_warnings:
            warn_group = make_preferences_group(
                title=_("Additional Dependent Packages Affected"),
                description=_("Detected via read-only APT simulation before execution."),
            )
            for msg in plan.collateral_warnings:
                row = make_action_row(title=msg)
                badge = Gtk.Label(label=_("Review"))
                badge.add_css_class("aex-badge")
                badge.add_css_class("aex-badge-warn")
                badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(badge)
                warn_group.add(row)
            content.append(warn_group)

        # Blocked items warning (if any)
        if plan.blocked_items:
            blocked_group = make_preferences_group(
                title=_("Protected Items Skipped"),
                description=_("These items are protected by AEXPack's safety engine and will not be modified."),
            )
            for item_title, reason in plan.blocked_items:
                row = make_action_row(title=item_title, subtitle=reason)
                badge = Gtk.Label(label=_("Protected"))
                badge.add_css_class("aex-badge")
                badge.add_css_class("aex-badge-protected")
                badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(badge)
                blocked_group.add(row)
            content.append(blocked_group)

        # User-space actions (Trash / user delete)
        if plan.user_actions:
            user_group = make_preferences_group(
                title=_("User-Space Actions (No Password Needed)"),
            )
            for act in plan.user_actions:
                row = make_action_row(
                    title=act.description,
                    subtitle=_("Recoverable via Trash") if act.use_trash else _("Permanent deletion"),
                )
                sz = Gtk.Label(label=format_bytes(act.estimated_bytes))
                sz.add_css_class("dim-label")
                sz.set_valign(Gtk.Align.CENTER)
                row.add_suffix(sz)
                user_group.add(row)
            content.append(user_group)

        # Privileged actions
        if plan.privileged_actions:
            priv_group = make_preferences_group(
                title=_("Administrator Actions (Single PolicyKit Prompt)"),
            )
            for act in plan.privileged_actions:
                row = make_action_row(title=act.description)
                if act.estimated_bytes > 0:
                    sz = Gtk.Label(label=format_bytes(act.estimated_bytes))
                    sz.add_css_class("dim-label")
                    sz.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(sz)
                priv_group.add(row)
            content.append(priv_group)

        clamp.set_child(content)
        scroll.set_child(clamp)
        toolbar_view.set_content(scroll)
        self.set_child(toolbar_view)

    def _on_confirm_clicked(self, _btn: Gtk.Button) -> None:
        self.close()
        GLib.idle_add(self._trigger_confirm)

    def _trigger_confirm(self) -> bool:
        self._on_confirm(self._plan)
        return False
