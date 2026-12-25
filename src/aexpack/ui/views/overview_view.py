"""Overview / Dashboard view styled after Ubuntu App Center with hero card, KPI grid, disk cards, and top package cards."""

from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Pango

from aexpack.i18n import _
from aexpack.models import AuditReport, CleanupCategory, PackageKind, PackageRecord
from aexpack.ui.helpers import (
    backend_badge_class,
    make_action_row,
    make_preferences_group,
    make_spin_row,
)
from aexpack.ui.widgets.storage_bar import BarSegment, StorageBar
from aexpack.utils.formatting import format_bytes


def _short_iso(ts: Optional[str]) -> str:
    if not ts:
        return _("Unknown")
    return ts.replace("T", " ")[:16]


class OverviewView(Gtk.ScrolledWindow):
    """App Center-inspired storage health dashboard with interactive cards and quick entry points."""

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
        clamp.set_maximum_size(920)
        clamp.set_margin_top(18)
        clamp.set_margin_bottom(28)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)

        self._root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        clamp.set_child(self._root)
        self.set_child(clamp)

        # ---- 1. Interactive KPI Metric Cards (Strictly 4x1 or 2x2 via window breakpoint) ----
        cards_flow = Gtk.FlowBox()
        cards_flow.add_css_class("aex-card-grid")
        cards_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        cards_flow.set_homogeneous(True)
        cards_flow.set_min_children_per_line(4)
        cards_flow.set_max_children_per_line(4)
        cards_flow.set_column_spacing(12)
        cards_flow.set_row_spacing(12)

        self._reclaim_val, self._reclaim_meta, self._reclaim_sub, c1 = self._make_metric_card(
            _("Reclaimable Space"), "user-trash-symbolic", "aex-metric-icon-amber", "cleanup"
        )
        self._footprint_val, self._footprint_meta, self._footprint_sub, c2 = self._make_metric_card(
            _("Installed Footprint"), "drive-harddisk-symbolic", "aex-metric-icon-cyan", "packages"
        )
        self._pkg_count_val, self._pkg_count_meta, self._pkg_count_sub, c3 = self._make_metric_card(
            _("Installed Packages"), "package-x-generic-symbolic", "aex-metric-icon-blue", "packages"
        )
        self._updates_val, self._updates_meta, self._updates_sub, c4 = self._make_metric_card(
            _("Pending Updates"), "software-updates-symbolic", "aex-metric-icon-green", "updates"
        )
        for card_btn in (c1, c2, c3, c4):
            self._append_card(cards_flow, card_btn)

        self._cards_flow = cards_flow
        self._root.append(cards_flow)

        # ---- 3. System Disk Partitions Cards (/ and /home) ----
        self._disk_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._root.append(self._disk_container)

        # ---- 4. Package Storage Breakdown Card ----
        viz_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        viz_section.append(
            self._make_section_header(
                _("Package Storage Breakdown"),
                _("Combined footprint across active Snap/APT packages and detected reclaimable debris."),
            )
        )
        viz_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        viz_card.add_css_class("card")
        viz_card.add_css_class("aex-content-card")
        self._storage_bar = StorageBar(height=16)
        viz_card.append(self._storage_bar)
        viz_section.append(viz_card)
        self._root.append(viz_section)

        # ---- 5. Top Largest Packages — App Center 2-Column Card Grid ----
        self._top_pkgs_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._root.append(self._top_pkgs_container)

        # ---- 6. Maintenance Highlights ----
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

        # ---- 7. System & Snap Health ----
        self._health_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._root.append(self._health_container)

        # ---- 8. Snap refresh.retain quick setting ----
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
        apply_retain_btn.add_css_class("suggested-action")
        apply_retain_btn.set_valign(Gtk.Align.CENTER)
        apply_retain_btn.connect(
            "clicked", lambda *_: self._on_set_snap_retain(int(self._retain_row.get_value()))
        )
        self._retain_row.add_suffix(apply_retain_btn)
        snap_settings_group.add(self._retain_row)
        self._root.append(snap_settings_group)

    @staticmethod
    def _append_card(flow: Gtk.FlowBox, widget: Gtk.Widget) -> None:
        flow.append(widget)
        child = flow.get_last_child()
        if child is not None:
            child.set_focusable(False)

    @staticmethod
    def _clear_box(box: Gtk.Box) -> None:
        child = box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            box.remove(child)
            child = nxt

    @staticmethod
    def _make_section_header(title: str, subtitle: str = "") -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t = Gtk.Label(label=title)
        t.set_xalign(0)
        t.add_css_class("heading")
        box.append(t)
        if subtitle:
            s = Gtk.Label(label=subtitle)
            s.set_xalign(0)
            s.set_wrap(True)
            s.add_css_class("dim-label")
            s.add_css_class("caption")
            box.append(s)
        return box

    def _make_metric_card(
        self, title: str, icon_name: str, icon_class: str, target_page: str
    ) -> tuple[Gtk.Label, Gtk.Label, Gtk.Label, Gtk.Button]:
        btn = Gtk.Button()
        btn.add_css_class("card")
        btn.add_css_class("aex-card-btn")
        btn.add_css_class("aex-metric-card")
        btn.connect("clicked", lambda *_: self._on_navigate(target_page))

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        inner.set_hexpand(True)
        inner.set_valign(Gtk.Align.START)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.set_pixel_size(16)
        icon.set_valign(Gtk.Align.CENTER)
        icon.add_css_class("aex-metric-icon")
        icon.add_css_class(icon_class)
        top_row.append(icon)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        top_row.append(spacer)

        meta_lbl = Gtk.Label(label="")
        meta_lbl.set_valign(Gtk.Align.CENTER)
        meta_lbl.set_visible(False)
        meta_lbl.add_css_class("aex-metric-meta")
        top_row.append(meta_lbl)
        inner.append(top_row)

        val_lbl = Gtk.Label(label="—")
        val_lbl.set_xalign(0)
        val_lbl.set_margin_top(6)
        val_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        val_lbl.add_css_class("aex-metric-value")
        inner.append(val_lbl)

        title_lbl = Gtk.Label(label=title)
        title_lbl.set_xalign(0)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.add_css_class("aex-metric-label")
        inner.append(title_lbl)

        bottom_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bottom_row.set_margin_top(2)
        sub_lbl = Gtk.Label(label="")
        sub_lbl.set_xalign(0)
        sub_lbl.set_hexpand(True)
        sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        sub_lbl.add_css_class("aex-metric-sub")
        bottom_row.append(sub_lbl)

        chev = Gtk.Image.new_from_icon_name("go-next-symbolic")
        chev.set_pixel_size(12)
        chev.set_valign(Gtk.Align.CENTER)
        chev.add_css_class("aex-metric-chev")
        bottom_row.append(chev)
        inner.append(bottom_row)

        btn.set_child(inner)
        return val_lbl, meta_lbl, sub_lbl, btn

    def _make_package_card(self, pkg: PackageRecord) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("card")
        btn.add_css_class("aex-card-btn")
        btn.add_css_class("aex-pkg-card")
        btn.set_sensitive(self._on_open_package is not None)
        if self._on_open_package is not None:
            btn.connect("clicked", lambda *_, p=pkg: self._on_open_package(p))

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        body.set_hexpand(True)
        body.set_valign(Gtk.Align.START)

        top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=pkg.name)
        name_lbl.set_xalign(0)
        name_lbl.set_hexpand(True)
        name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        name_lbl.set_width_chars(8)
        name_lbl.add_css_class("heading")
        top_line.append(name_lbl)

        sz_lbl = Gtk.Label(label=format_bytes(pkg.storage.total_bytes))
        sz_lbl.set_valign(Gtk.Align.CENTER)
        sz_lbl.add_css_class("aex-mono")
        sz_lbl.add_css_class("caption")
        sz_lbl.add_css_class("aex-pkg-size")
        top_line.append(sz_lbl)
        body.append(top_line)

        sub_lbl = Gtk.Label(label=pkg.summary or pkg.version or "")
        sub_lbl.set_xalign(0)
        sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        sub_lbl.set_width_chars(8)
        sub_lbl.add_css_class("dim-label")
        sub_lbl.add_css_class("caption")
        body.append(sub_lbl)

        meta_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        meta_line.set_margin_top(2)
        b_tag = Gtk.Label(label=pkg.backend.upper())
        b_tag.add_css_class("aex-badge")
        b_tag.add_css_class(backend_badge_class(pkg.backend))
        meta_line.append(b_tag)

        if pkg.has_obsolete_revisions:
            obs = Gtk.Label(label=_("Obsolete Revs"))
            obs.add_css_class("aex-badge")
            obs.add_css_class("aex-badge-warn")
            meta_line.append(obs)
        elif pkg.is_running:
            run_b = Gtk.Label(label=_("Running"))
            run_b.add_css_class("aex-badge")
            run_b.add_css_class("aex-badge-warn")
            meta_line.append(run_b)

        body.append(meta_line)
        btn.set_child(body)
        return btn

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
        total_pkgs = len(report.packages)
        total_updates = len(report.updates)
        total_cleanup = len(report.cleanup_items)

        # Metric cards
        self._reclaim_val.set_text(format_bytes(reclaim_total))
        if reclaim_total > 0 and total_footprint > 0:
            pct = (reclaim_total / total_footprint) * 100.0
            self._reclaim_meta.set_text(f"{pct:.1f}%" if pct >= 0.1 else "<0.1%")
            self._reclaim_meta.set_visible(True)
        else:
            self._reclaim_meta.set_text(_("Clean"))
            self._reclaim_meta.set_visible(True)
        self._reclaim_sub.set_text(
            _("{count} item(s)").format(count=total_cleanup) if total_cleanup > 0 else _("Nothing to clean")
        )

        self._footprint_val.set_text(format_bytes(total_footprint))
        active_sources = 2 + (1 if report.flatpak_packages or flatpak_reclaim > 0 else 0)
        self._footprint_meta.set_text(_("{n} sources").format(n=active_sources))
        self._footprint_meta.set_visible(True)
        fp_parts = [f"{format_bytes(report.total_snap_bytes)} Snap", f"{format_bytes(report.total_apt_bytes)} APT"]
        if report.total_flatpak_bytes > 0:
            fp_parts.append(f"{format_bytes(report.total_flatpak_bytes)} Flatpak")
        self._footprint_sub.set_text(" · ".join(fp_parts))

        self._pkg_count_val.set_text(f"{total_pkgs:,}")
        app_count = sum(1 for p in report.packages if p.install_reason == "manual" or p.kind == PackageKind.APP)
        self._pkg_count_meta.set_text(_("{n} apps").format(n=app_count))
        self._pkg_count_meta.set_visible(True)
        pkg_counts = [f"{len(report.snap_packages)} Snap", f"{len(report.apt_packages)} APT"]
        if report.flatpak_packages:
            pkg_counts.append(f"{len(report.flatpak_packages)} Flatpak")
        self._pkg_count_sub.set_text(" · ".join(pkg_counts))

        self._updates_val.set_text(str(total_updates))
        self._updates_meta.set_text(_("Up to date") if total_updates == 0 else _("Available"))
        self._updates_meta.set_visible(True)
        total_dl = sum(u.download_bytes or 0 for u in report.updates)
        if total_updates == 0:
            self._updates_sub.set_text(_("All packages current"))
        elif total_dl > 0:
            self._updates_sub.set_text(_("{size} download").format(size=format_bytes(total_dl)))
        else:
            self._updates_sub.set_text(_("Ready to install"))

        # System Disk Partitions — Side-by-side cards
        self._clear_box(self._disk_container)
        if report.disk_partitions:
            self._disk_container.append(self._make_section_header(_("System Disk Space")))
            disk_flow = Gtk.FlowBox()
            disk_flow.add_css_class("aex-card-grid")
            disk_flow.set_selection_mode(Gtk.SelectionMode.NONE)
            disk_flow.set_homogeneous(True)
            disk_cols = min(2, len(report.disk_partitions))
            disk_flow.set_min_children_per_line(disk_cols)
            disk_flow.set_max_children_per_line(disk_cols)
            disk_flow.set_column_spacing(12)
            disk_flow.set_row_spacing(12)

            for part in report.disk_partitions:
                pct = int(round(part.used_fraction * 100))
                dcard = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
                dcard.add_css_class("card")
                dcard.add_css_class("aex-content-card")

                dtop = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                dtitle = Gtk.Label(label=_("Partition {mount}").format(mount=part.mount_point))
                dtitle.set_xalign(0)
                dtitle.set_hexpand(True)
                dtitle.add_css_class("heading")
                dtop.append(dtitle)

                if pct >= 90:
                    badge = Gtk.Label(label=_("Low Space"))
                    badge.add_css_class("aex-badge")
                    badge.add_css_class("aex-badge-danger")
                    badge.set_valign(Gtk.Align.CENTER)
                    dtop.append(badge)
                else:
                    pct_lbl = Gtk.Label(label=f"{pct}%")
                    pct_lbl.add_css_class("aex-mono")
                    pct_lbl.add_css_class("dim-label")
                    pct_lbl.set_valign(Gtk.Align.CENTER)
                    dtop.append(pct_lbl)
                dcard.append(dtop)

                pbar = Gtk.ProgressBar()
                pbar.set_fraction(max(0.0, min(1.0, part.used_fraction)))
                dcard.append(pbar)

                dsub = Gtk.Label(
                    label=_("{free} free of {total} ({used} used — {pct}%)").format(
                        free=format_bytes(part.free_bytes),
                        total=format_bytes(part.total_bytes),
                        used=format_bytes(part.used_bytes),
                        pct=pct,
                    )
                )
                dsub.set_xalign(0)
                dsub.set_ellipsize(Pango.EllipsizeMode.END)
                dsub.add_css_class("dim-label")
                dsub.add_css_class("caption")
                dcard.append(dsub)

                self._append_card(disk_flow, dcard)

            self._disk_container.append(disk_flow)

        # Storage bar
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

        # Top 6 Largest Packages — App Center 2-column Card Grid
        self._clear_box(self._top_pkgs_container)
        top_pkgs = sorted(report.packages, key=lambda p: -p.storage.total_bytes)[:6]
        if top_pkgs:
            self._top_pkgs_container.append(
                self._make_section_header(
                    _("Top Largest Installed Packages"),
                    _("Click any package to inspect its full storage breakdown."),
                )
            )
            pkg_grid = Gtk.FlowBox()
            pkg_grid.add_css_class("aex-card-grid")
            pkg_grid.set_selection_mode(Gtk.SelectionMode.NONE)
            pkg_grid.set_homogeneous(True)
            pkg_grid.set_min_children_per_line(2)
            pkg_grid.set_max_children_per_line(2)
            pkg_grid.set_column_spacing(12)
            pkg_grid.set_row_spacing(12)
            for pkg in top_pkgs:
                self._append_card(pkg_grid, self._make_package_card(pkg))
            self._top_pkgs_container.append(pkg_grid)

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

        if report.snap_refresh_retain is not None:
            self._retain_row.set_value(float(report.snap_refresh_retain))
