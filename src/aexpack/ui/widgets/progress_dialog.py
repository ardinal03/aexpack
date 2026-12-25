"""Live operation progress Adw.Dialog with animated spinner, elapsed timer, and streaming log."""

from __future__ import annotations

import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from aexpack.i18n import _
from aexpack.models import ExecutionEvent, ExecutionSummary
from aexpack.utils.formatting import format_bytes


class ProgressDialog(Adw.Dialog):
    """Displays real-time animated progress and streaming logs while operations execute."""

    def __init__(self, title: str) -> None:
        super().__init__()
        self._running = True
        self._started_at = time.monotonic()
        self._base_status = _("Waiting for authentication...")
        self._pulse_source_id: int = 0
        self._completed_steps = 0
        self._total_steps = 0

        self.set_title(title)
        self.set_can_close(False)
        self.set_content_width(560)
        self.set_content_height(420)

        toolbar_view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)

        self._close_btn = Gtk.Button(label=_("Done"))
        self._close_btn.add_css_class("suggested-action")
        self._close_btn.set_sensitive(False)
        self._close_btn.connect("clicked", lambda *_: self.close())
        header.pack_end(self._close_btn)
        toolbar_view.add_top_bar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(18)
        box.set_margin_end(18)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._spinner = Gtk.Spinner()
        self._spinner.start()
        status_row.append(self._spinner)

        self._status_label = Gtk.Label(label=self._base_status)
        self._status_label.set_use_markup(False)
        self._status_label.set_xalign(0)
        self._status_label.set_wrap(True)
        self._status_label.set_hexpand(True)
        self._status_label.add_css_class("heading")
        status_row.append(self._status_label)

        self._elapsed_label = Gtk.Label(label="0s")
        self._elapsed_label.add_css_class("dim-label")
        self._elapsed_label.add_css_class("caption")
        self._elapsed_label.add_css_class("aex-mono")
        status_row.append(self._elapsed_label)
        box.append(status_row)

        self._progress = Gtk.ProgressBar()
        self._progress.set_show_text(True)
        self._progress.set_text(_("Working..."))
        self._progress.set_pulse_step(0.08)
        box.append(self._progress)

        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_vexpand(True)
        log_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        log_scroll.add_css_class("aex-log-frame")

        self._log_buffer = Gtk.TextBuffer()
        self._log_view = Gtk.TextView(buffer=self._log_buffer)
        self._log_view.set_editable(False)
        self._log_view.set_cursor_visible(False)
        self._log_view.set_monospace(True)
        self._log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        log_scroll.set_child(self._log_view)
        box.append(log_scroll)

        toolbar_view.set_content(box)
        self.set_child(toolbar_view)

        self._pulse_source_id = GLib.timeout_add(140, self._on_tick)
        self.connect("closed", self._on_closed)

    def _on_tick(self) -> bool:
        if not self._running:
            self._pulse_source_id = 0
            return False
        elapsed = int(time.monotonic() - self._started_at)
        self._elapsed_label.set_text(f"{elapsed}s")
        # Always pulse while an active command is executing so the user sees live motion
        self._progress.pulse()
        return True

    def _on_closed(self, _dlg: Adw.Dialog) -> None:
        self._stop_animation()

    def _stop_animation(self) -> None:
        self._running = False
        self._spinner.stop()
        if self._pulse_source_id:
            GLib.source_remove(self._pulse_source_id)
            self._pulse_source_id = 0

    def handle_event(self, event: ExecutionEvent) -> None:
        if event.total > 0:
            self._total_steps = event.total

        if event.event == "progress":
            self._base_status = event.message or self._base_status
            self._status_label.set_text(self._base_status)
            if self._total_steps > 0:
                self._progress.set_text(
                    _("Step {step} of {total} — running...").format(
                        step=event.step, total=self._total_steps
                    )
                )
            if event.message:
                self._append_log(f">>> {event.message}\n")
        elif event.event == "log":
            if event.message:
                self._append_log(f"    {event.message}\n")
        elif event.event == "item_done":
            self._completed_steps = max(self._completed_steps, event.step)
            if event.message:
                self._append_log(f"[OK] {event.message}\n")
        elif event.event == "error":
            if event.message:
                self._append_log(f"[ERR] {event.message}\n")

    def mark_finished(self, summary: ExecutionSummary) -> None:
        self._stop_animation()
        elapsed = int(time.monotonic() - self._started_at)
        self._elapsed_label.set_text(f"{elapsed}s")
        self._progress.set_fraction(1.0)
        self._progress.set_text("100%")
        self.set_can_close(True)
        self._close_btn.set_sensitive(True)

        if summary.failed == 0:
            if summary.reclaimed_bytes > 0:
                self._status_label.set_text(
                    _("Completed successfully — reclaimed {size}.").format(
                        size=format_bytes(summary.reclaimed_bytes)
                    )
                )
            else:
                self._status_label.set_text(_("Completed successfully."))
        else:
            self._status_label.set_text(
                _("Finished with {failed} error(s) ({ok} succeeded).").format(
                    failed=summary.failed, ok=summary.succeeded
                )
            )
            for err in summary.errors:
                self._append_log(f"[ERR] {err}\n")

    def _append_log(self, text: str) -> None:
        end_iter = self._log_buffer.get_end_iter()
        self._log_buffer.insert(end_iter, text)
        mark = self._log_buffer.create_mark(None, self._log_buffer.get_end_iter(), False)
        self._log_view.scroll_to_mark(mark, 0.0, False, 0.0, 1.0)
