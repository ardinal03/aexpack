"""Export AuditReport summaries to Markdown or JSON files."""

from __future__ import annotations

import json
from pathlib import Path

from aexpack.models import AuditReport
from aexpack.utils.formatting import format_bytes


def export_report_json(report: AuditReport) -> str:
    payload = {
        "scanned_at": report.scanned_at.isoformat(),
        "disk_partitions": [
            {
                "mount_point": d.mount_point,
                "total_bytes": d.total_bytes,
                "used_bytes": d.used_bytes,
                "free_bytes": d.free_bytes,
            }
            for d in report.disk_partitions
        ],
        "summary": {
            "snap_packages": len(report.snap_packages),
            "apt_packages": len(report.apt_packages),
            "flatpak_packages": len(report.flatpak_packages),
            "total_snap_bytes": report.total_snap_bytes,
            "total_apt_bytes": report.total_apt_bytes,
            "total_flatpak_bytes": report.total_flatpak_bytes,
            "total_reclaimable_bytes": report.total_reclaimable_bytes,
            "snap_loop_mounts": report.snap_loop_mounts,
            "snap_refresh_retain": report.snap_refresh_retain,
            "snap_refresh_last": report.snap_refresh_last,
            "snap_refresh_next": report.snap_refresh_next,
            "snap_held_packages": report.snap_held_packages,
            "apt_held_packages": report.apt_held_packages,
            "apt_broken_packages": report.apt_broken_packages,
            "updates_count": len(report.updates),
        },
        "top_packages": [
            {
                "name": p.name,
                "backend": p.backend,
                "version": p.version,
                "total_bytes": p.storage.total_bytes,
                "obsolete_revisions_bytes": p.storage.obsolete_revisions_bytes,
                "user_data_bytes": p.storage.user_data_bytes,
            }
            for p in sorted(report.packages, key=lambda x: -x.storage.total_bytes)[:20]
        ],
        "cleanup_items": [
            {
                "id": i.item_id,
                "backend": i.backend,
                "category": i.category.value,
                "title": i.title,
                "subtitle": i.subtitle,
                "size_bytes": i.size_bytes,
                "risk_level": i.risk_level.value,
            }
            for i in report.cleanup_items
        ],
    }
    return json.dumps(payload, indent=2)


def export_report_markdown(report: AuditReport) -> str:
    lines: list[str] = [
        "# AEXPack Storage & Package Audit Report",
        "",
        f"- **Scanned at**: {report.scanned_at.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Installed Packages**: {len(report.snap_packages)} Snap, {len(report.apt_packages)} APT"
        + (f", {len(report.flatpak_packages)} Flatpak" if report.flatpak_packages else ""),
        f"- **Total Reclaimable Space**: {format_bytes(report.total_reclaimable_bytes)}",
        f"- **Snap Loop Mounts**: {report.snap_loop_mounts} (retain={report.snap_refresh_retain})",
        f"- **Pending Updates**: {len(report.updates)}",
        "",
    ]

    if report.disk_partitions:
        lines.append("## Disk Partitions")
        lines.append("")
        lines.append("| Mount | Used | Free | Total |")
        lines.append("|---|---:|---:|---:|")
        for d in report.disk_partitions:
            pct = int(round(d.used_fraction * 100))
            lines.append(
                f"| `{d.mount_point}` | {format_bytes(d.used_bytes)} ({pct}%) | {format_bytes(d.free_bytes)} | {format_bytes(d.total_bytes)} |"
            )
        lines.append("")

    if report.apt_broken_packages or report.apt_held_packages or report.snap_held_packages:
        lines.append("## Package Health Alerts")
        lines.append("")
        if report.apt_broken_packages:
            lines.append(f"- **Broken / Half-Configured APT**: {', '.join(report.apt_broken_packages)}")
        if report.apt_held_packages:
            lines.append(f"- **Held APT Packages**: {', '.join(report.apt_held_packages)}")
        if report.snap_held_packages:
            lines.append(f"- **Held Snap Packages**: {', '.join(report.snap_held_packages)}")
        lines.append("")

    lines.append("## Top 15 Largest Packages")
    lines.append("")
    lines.append("| Package | Backend | Total Size | Obsolete Revs | User Data |")
    lines.append("|---|---|---:|---:|---:|")
    for p in sorted(report.packages, key=lambda x: -x.storage.total_bytes)[:15]:
        lines.append(
            f"| `{p.name}` | {p.backend.upper()} | {format_bytes(p.storage.total_bytes)} | "
            f"{format_bytes(p.storage.obsolete_revisions_bytes)} | {format_bytes(p.storage.user_data_bytes)} |"
        )
    lines.append("")

    lines.append("## Cleanup Audit Items")
    lines.append("")
    if not report.cleanup_items:
        lines.append("_No reclaimable items detected._")
    else:
        lines.append("| Category | Item | Size | Risk |")
        lines.append("|---|---|---:|---|")
        for item in report.cleanup_items:
            lines.append(
                f"| `{item.category.value}` | {item.title} | {format_bytes(item.size_bytes)} | {item.risk_level.value} |"
            )
    lines.append("")
    return "\n".join(lines)


def write_report(report: AuditReport, target_path: Path | str) -> None:
    path = Path(target_path)
    content = export_report_json(report) if path.suffix.lower() == ".json" else export_report_markdown(report)
    path.write_text(content, encoding="utf-8")
