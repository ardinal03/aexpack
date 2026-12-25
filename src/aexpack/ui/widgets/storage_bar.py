"""Pure GTK4 GPU-accelerated segmented storage bar widget (zero Cairo dependency)."""

from __future__ import annotations

from dataclasses import dataclass

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, Graphene, Gsk, Gtk

from aexpack.utils.formatting import format_bytes


@dataclass(slots=True)
class BarSegment:
    label: str
    value: int
    color_hex: str


def _parse_rgba(color_hex: str) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if not rgba.parse(color_hex):
        rgba.parse("#3584e4")
    return rgba


def _make_rect(x: float, y: float, w: float, h: float) -> Graphene.Rect:
    rect = Graphene.Rect()
    rect.init(x, y, max(0.0, w), max(0.0, h))
    return rect


def _make_rounded_rect(x: float, y: float, w: float, h: float, radius: float) -> Gsk.RoundedRect:
    rr = Gsk.RoundedRect()
    rr.init_from_rect(_make_rect(x, y, w, h), radius)
    return rr


class _ColorDot(Gtk.Widget):
    """Circular legend indicator rendered via Gtk.Snapshot (no Cairo)."""

    def __init__(self, color_hex: str, size: int = 10) -> None:
        super().__init__()
        self._rgba = _parse_rgba(color_hex)
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.set_halign(Gtk.Align.CENTER)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        w = float(self.get_width())
        h = float(self.get_height())
        if w <= 0 or h <= 0:
            return
        radius = min(w, h) / 2.0
        snapshot.push_rounded_clip(_make_rounded_rect(0.0, 0.0, w, h, radius))
        snapshot.append_color(self._rgba, _make_rect(0.0, 0.0, w, h))
        snapshot.pop()


class _SegmentedTrack(Gtk.Widget):
    """Horizontal rounded bar rendered via Gtk.Snapshot (no Cairo)."""

    def __init__(self, height: int = 16) -> None:
        super().__init__()
        self._segments: list[BarSegment] = []
        self._track_rgba = Gdk.RGBA()
        self._track_rgba.red = 0.5
        self._track_rgba.green = 0.5
        self._track_rgba.blue = 0.5
        self._track_rgba.alpha = 0.18
        self.set_size_request(-1, height)
        self.set_hexpand(True)

    def set_segments(self, segments: list[BarSegment]) -> None:
        self._segments = segments
        self.queue_draw()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        width = float(self.get_width())
        height = float(self.get_height())
        if width <= 0 or height <= 0:
            return

        radius = min(height / 2.0, 8.0)
        snapshot.push_rounded_clip(_make_rounded_rect(0.0, 0.0, width, height, radius))

        # Neutral background track
        snapshot.append_color(self._track_rgba, _make_rect(0.0, 0.0, width, height))

        total = sum(s.value for s in self._segments)
        if total > 0:
            x = 0.0
            gap = 1.5
            for idx, seg in enumerate(self._segments):
                seg_w = (seg.value / total) * width
                if idx == len(self._segments) - 1:
                    seg_w = max(0.0, width - x)
                else:
                    seg_w = max(seg_w, 3.0)
                if x < width and seg_w > 0:
                    draw_w = min(seg_w, width - x)
                    snapshot.append_color(_parse_rgba(seg.color_hex), _make_rect(x, 0.0, draw_w, height))
                x += seg_w + gap

        snapshot.pop()


class StorageBar(Gtk.Box):
    """Displays a rounded segmented bar with a color-coded legend (pure GTK4)."""

    def __init__(self, height: int = 16) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._track = _SegmentedTrack(height=height)
        self.append(self._track)

        self._legend = Gtk.FlowBox()
        self._legend.set_selection_mode(Gtk.SelectionMode.NONE)
        self._legend.set_row_spacing(6)
        self._legend.set_column_spacing(14)
        self._legend.set_max_children_per_line(6)
        self.append(self._legend)

    def set_segments(self, segments: list[BarSegment]) -> None:
        positive = [s for s in segments if s.value > 0]
        self._track.set_segments(positive)

        child = self._legend.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._legend.remove(child)
            child = nxt

        for seg in positive:
            item = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            dot = _ColorDot(seg.color_hex, size=10)
            lbl = Gtk.Label(label=f"{seg.label}: {format_bytes(seg.value)}")
            lbl.set_use_markup(False)
            lbl.add_css_class("caption")
            item.append(dot)
            item.append(lbl)
            self._legend.append(item)
