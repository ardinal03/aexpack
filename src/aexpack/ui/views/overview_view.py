"""Overview / Dashboard view with disk partitions, system health, and top largest packages."""

from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from aexpack.i18n import _
from aexpack.models import AuditReport, CleanupCategory, PackageRecord
from aexpack.ui.helpers import make_action_row, make_preferences_group, make_spin_row
from aexpack.ui.widgets.storage_bar import BarSegment, StorageBar
from aexpack.utils.formatting import format_bytes


def _short_iso(ts: Optional[str]) -> str:
    if not ts:
        return _("Unknown")
    return ts.replace("T", " ")[:16]


class OverviewView(Gtk.ScrolledWindow):
    """High-level storage health dashboard, disk partitions, Snap/APT health, and quick entry points."""

    def __init__(
        self,
        on_navigate: Callable[[str], None],
        on_set_snap_retain: Callable[[int], None],
        on_open_package: Optional[Callable[[PackageRecord], None]] = None,
    ) -> None:
        super().__init__()
        self._on_navigate = on_navigate
        self._on_set_snap_retain = on_set_snap_retain
        self._on_open_package = on_open_package
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(880)
        clamp.set_margin_top(24)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)

        self._root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        clamp.set_child(self._root)
        self.set_child(clamp)

        # Metric cards row
        cards_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        cards_grid.set_homogeneous(True)
        self._reclaim_val, self._reclaim_sub, card1 = self._make_metric_card(_("Reclaimable Space"))
        self._footprint_val, self._footprint_sub, card2 = self._make_metric_card(_("Installed Footprint"))
        self._pkg_count_val, self._pkg_count_sub, card3 = self._make_metric_card(_("Installed Packages"))
        self._updates_val, self._updates_sub, card4 = self._make_metric_card(_("Pending Updates"))
        for c in (card1, card2, card3, card4):
            cards_grid.append(c)
        self._root.append(cards_grid)

        # System Disk Partitions (/ and /home)
        self._disk_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._root.append(self._disk_container)

        # Visual breakdown card
        viz_group = make_preferences_group(
            title=_("Package Storage Breakdown"),
            description=_("Combined footprint across active Snap/APT packages and detected reclaimable debris."),
        )
        viz_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        viz_box.add_css_class("card")
        viz_box.set_margin_top(4)
        viz_box.set_margin_bottom(4)
        viz_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        viz_inner.set_margin_top(16)
        viz_inner.set_margin_bottom(16)
        viz_inner.set_margin_start(16)
        viz_inner.set_margin_end(16)
        self._storage_bar = StorageBar(height=18)
        viz_inner.append(self._storage_bar)
        viz_box.append(viz_inner)
        viz_group.add(viz_box)
        self._root.append(viz_group)

        # Highlights / actionable rows
        self._highlights_group = make_preferences_group(title=_("Maintenance Highlights"))
        self._snap_revs_row = self._make_nav_row(
            _("Obsolete Snap Revisions"), _("Scanning..."), "cleanup"
        )
        self._snap_data_row = self._make_nav_row(
            _("Snap Snapshots, Cache & Orphaned Data"), _("Scanning..."), "cleanup"
        )
        self._apt_cleanup_row = self._make_nav_row(
            _("APT Unused Dependencies, Residual Configs, Cache & Old Kernels"),
            _("Scanning..."),
            "cleanup",
        )
        self._updates_row = self._make_nav_row(
            _("Available Updates (Snap & APT)"), _("Scanning..."), "updates"
        )
        for row in (self._snap_revs_row, self._snap_data_row, self._apt_cleanup_row, self._updates_row):
            self._highlights_group.add(row)
        self._root.append(self._highlights_group)

        # System & Snap Health container (loop mounts, schedule, held/broken packages)
        self._health_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._root.append(self._health_container)

        # Top 5 Largest Packages container
        self._top_pkgs_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._root.append(self._top_pkgs_container)

        # Snap refresh.retain quick setting
        snap_settings_group = make_preferences_group(
            title=_("Snap Retention Policy"),
            description=_("Controls how many old Snap revisions snapd retains on disk after upgrades (minimum 2)."),
        )
        adj = Gtk.Adjustment(value=2, lower=2, upper=20, step_increment=1, page_increment=1)
        self._retain_row = make_spin_row(
            title=_("Retained Revisions (system refresh.retain)"),
            subtitle=_("Lowering to 2 minimizes obsolete revision disk usage"),
            adjustment=adj,
        )
        apply_retain_btn = Gtk.Button(label=_("Apply"))
        apply_retain_btn.set_valign(Gtk.Align.CENTER)
        apply_retain_btn.connect(
            "clicked", lambda *_: self._on_set_snap_retain(int(self._retain_row.get_value()))
        )
        self._retain_row.add_suffix(apply_retain_btn)
        snap_settings_group.add(self._retain_row)
        self._root.append(snap_settings_group)

        # Last scanned caption
        self._footer_label = Gtk.Label(label="")
        self._footer_label.add_css_class("dim-label")
        self._footer_label.add_css_class("caption")
        self._footer_label.set_xalign(0)
        self._root.append(self._footer_label)

    @staticmethod
    def _clear_box(box: Gtk.Box) -> None:
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    def _make_metric_card(self, title: str) -> tuple[Gtk.Label, Gtk.Label, Gtk.Box]:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.add_css_class("card")
        card.add_css_class("aex-metric-card")
        val_lbl = Gtk.Label(label="—")
        val_lbl.set_xalign(0)
        val_lbl.add_css_class("aex-metric-value")
        title_lbl = Gtk.Label(label=title)
        title_lbl.set_xalign(0)
        title_lbl.set_wrap(True)
        title_lbl.add_css_class("aex-metric-label")
        sub_lbl = Gtk.Label(label="")
        sub_lbl.set_xalign(0)
        sub_lbl.set_wrap(True)
        sub_lbl.set_visible(False)
        sub_lbl.add_css_class("aex-metric-sub")
        sub_lbl.add_css_class("aex-mono")
        card.append(val_lbl)
        card.append(title_lbl)
        card.append(sub_lbl)
        return val_lbl, sub_lbl, card

    def _make_nav_row(self, title: str, subtitle: str, target_page: str) -> Adw.ActionRow:
        row = make_action_row(title=title, subtitle=subtitle)
        row.set_activatable(True)
        chevron = Gtk.Image.new_from_icon_name("go-next-symbolic")
        chevron.set_valign(Gtk.Align.CENTER)
        row.add_suffix(chevron)
        row.connect("activated", lambda *_: self._on_navigate(target_page))
        return row

    def update_report(self, report: AuditReport) -> None:
        reclaim_total = report.total_reclaimable_bytes
        snap_reclaim = report.reclaimable_by_backend("snap")
        apt_reclaim = report.reclaimable_by_backend("apt")
        flatpak_reclaim = report.reclaimable_by_backend("flatpak")
        total_footprint = report.total_snap_bytes + report.total_apt_bytes + report.total_flatpak_bytes

        self._reclaim_val.set_text(format_bytes(reclaim_total))
        self._footprint_val.set_text(format_bytes(total_footprint))
        total_pkgs = len(report.packages)
        self._pkg_count_val.set_text(f"{total_pkgs:,}")
        pkg_counts = [f"{len(report.snap_packages)} Snap", f"{len(report.apt_packages)} APT"]
        if report.flatpak_packages:
            pkg_counts.append(f"{len(report.flatpak_packages)} Flatpak")
        self._pkg_count_sub.set_text(" · ".join(pkg_counts))
        self._pkg_count_sub.set_visible(True)
        self._updates_val.set_text(str(len(report.updates)))

        # System Disk Partitions
        self._clear_box(self._disk_container)
        if report.disk_partitions:
            disk_group = make_preferences_group(title=_("System Disk Space"))
            for part in report.disk_partitions:
                pct = int(round(part.used_fraction * 100))
                row = make_action_row(
                    title=_("Partition {mount}").format(mount=part.mount_point),
                    subtitle=_("{free} free of {total} ({used} used — {pct}%)").format(
                        free=format_bytes(part.free_bytes),
                        total=format_bytes(part.total_bytes),
                        used=format_bytes(part.used_bytes),
                        pct=pct,
                    ),
                )
                pbar = Gtk.ProgressBar()
                pbar.set_fraction(max(0.0, min(1.0, part.used_fraction)))
                pbar.set_size_request(130, -1)
                pbar.set_valign(Gtk.Align.CENTER)
                row.add_suffix(pbar)
                if pct >= 90:
                    badge = Gtk.Label(label=_("Low Space"))
                    badge.add_css_class("aex-badge")
                    badge.add_css_class("aex-badge-danger")
                    badge.set_valign(Gtk.Align.CENTER)
                    row.add_suffix(badge)
                disk_group.add(row)
            self._disk_container.append(disk_group)

        snap_active = max(0, report.total_snap_bytes - snap_reclaim)
        apt_active = max(0, report.total_apt_bytes - apt_reclaim)
        flatpak_active = max(0, report.total_flatpak_bytes - flatpak_reclaim)
        segments = [
            BarSegment(_("Snap Active & Data"), snap_active, "#38BDF8"),
            BarSegment(_("Snap Reclaimable"), snap_reclaim, "#F59E0B"),
            BarSegment(_("APT Installed"), apt_active, "#4F8CFF"),
            BarSegment(_("APT Reclaimable"), apt_reclaim, "#EF4444"),
        ]
        if report.flatpak_packages or flatpak_reclaim > 0:
            segments.append(BarSegment(_("Flatpak Installed"), flatpak_active, "#10B981"))
            segments.append(BarSegment(_("Flatpak Reclaimable"), flatpak_reclaim, "#8B5CF6"))
        self._storage_bar.set_segments(segments)

        # Highlights
        old_revs = [i for i in report.cleanup_items if i.category == CleanupCategory.SNAP_OLD_REVISIONS]
        old_revs_bytes = sum(i.size_bytes or 0 for i in old_revs)
        self._snap_revs_row.set_subtitle(
            _("{count} disabled revision(s) — {size} reclaimable").format(
                count=len(old_revs), size=format_bytes(old_revs_bytes)
            )
            if old_revs
            else _("No disabled Snap revisions found")
        )

        snap_other = [
            i
            for i in report.cleanup_items
            if i.backend == "snap" and i.category != CleanupCategory.SNAP_OLD_REVISIONS
        ]
        snap_other_bytes = sum(i.size_bytes or 0 for i in snap_other)
        extra_note = "" if report.snap_cache_scanned else _(" (+ protected cache unscanned)")
        self._snap_data_row.set_subtitle(
            _("{count} item(s) — {size}{note}").format(
                count=len(snap_other), size=format_bytes(snap_other_bytes), note=extra_note
            )
        )

        apt_items = [i for i in report.cleanup_items if i.backend == "apt"]
        self._apt_cleanup_row.set_subtitle(
            _("{count} item(s) — {size} reclaimable").format(
                count=len(apt_items), size=format_bytes(apt_reclaim)
            )
            if apt_items
            else _("APT caches and dependencies are clean")
        )

        self._updates_row.set_subtitle(
            _("{count} update(s) ready to install").format(count=len(report.updates))
            if report.updates
            else _("All installed Snap and APT packages are up to date")
        )

        # System & Snap Health
        self._clear_box(self._health_container)
        health_group = make_preferences_group(title=_("System & Snap Health"))
        loop_row = make_action_row(
            title=_("Snap Loop Mounts & Refresh Schedule"),
            subtitle=_("{mounts} active /dev/loop mounts · Last refresh: {last} · Next: {nxt}").format(
                mounts=report.snap_loop_mounts,
                last=_short_iso(report.snap_refresh_last),
                nxt=_short_iso(report.snap_refresh_next),
            ),
        )
        health_group.add(loop_row)

        if report.apt_broken_packages:
            brk_row = make_action_row(
                title=_("Broken / Half-Configured APT Packages"),
                subtitle=", ".join(report.apt_broken_packages[:12]),
            )
            badge = Gtk.Label(label=_("Attention"))
            badge.add_css_class("aex-badge")
            badge.add_css_class("aex-badge-danger")
            badge.set_valign(Gtk.Align.CENTER)
            brk_row.add_suffix(badge)
            health_group.add(brk_row)

        all_held = [f"snap:{s}" for s in report.snap_held_packages] + [
            f"apt:{p}" for p in report.apt_held_packages
        ]
        if all_held:
            held_row = make_action_row(
                title=_("Held Packages (Updates Paused)"),
                subtitle=", ".join(all_held[:12]) + ("..." if len(all_held) > 12 else ""),
            )
            badge = Gtk.Label(label=_("Held"))
            badge.add_css_class("aex-badge")
            badge.add_css_class("aex-badge-warn")
            badge.set_valign(Gtk.Align.CENTER)
            held_row.add_suffix(badge)
            health_group.add(held_row)

        if not report.apt_broken_packages and not all_held:
            ok_row = make_action_row(
                title=_("Package Integrity"),
                subtitle=_("No broken, half-configured, or held packages detected"),
            )
            health_group.add(ok_row)

        self._health_container.append(health_group)

        # Top 5 Largest Packages
        self._clear_box(self._top_pkgs_container)
        top_pkgs = sorted(report.packages, key=lambda p: -p.storage.total_bytes)[:5]
        if top_pkgs:
            top_group = make_preferences_group(
                title=_("Top 5 Largest Installed Packages"),
                description=_("Click any package to inspect its full storage breakdown."),
            )
            for pkg in top_pkgs:
                row = make_action_row(
                    title=pkg.name,
                    subtitle=pkg.summary or pkg.version,
                )
                row.set_subtitle_lines(1)
                row.set_activatable(self._on_open_package is not None)
                if self._on_open_package is not None:
                    row.connect("activated", lambda *_, p=pkg: self._on_open_package(p))

                badge = Gtk.Label(label=pkg.backend.upper())
                badge.add_css_class("aex-badge")
                badge.add_css_class(
                    "aex-badge-snap"
                    if pkg.backend == "snap"
                    else "aex-badge-flatpak"
                    if pkg.backend == "flatpak"
                    else "aex-badge-apt"
                )
                badge.set_valign(Gtk.Align.CENTER)
                row.add_suffix(badge)

                sz = Gtk.Label(label=format_bytes(pkg.storage.total_bytes))
                sz.add_css_class("heading")
                sz.add_css_class("aex-mono")
                sz.set_valign(Gtk.Align.CENTER)
                row.add_suffix(sz)

                chev = Gtk.Image.new_from_icon_name("go-next-symbolic")
                chev.set_valign(Gtk.Align.CENTER)
                row.add_suffix(chev)
                top_group.add(row)
            self._top_pkgs_container.append(top_group)

        if report.snap_refresh_retain is not None:
            self._retain_row.set_value(float(report.snap_refresh_retain))

        ts = report.scanned_at.strftime("%H:%M:%S")
        warn_suffix = f" · {len(report.warnings)} warning(s)" if report.warnings else ""
        self._footer_label.set_text(_("Last scanned at {time}{warn}").format(time=ts, warn=warn_suffix))
