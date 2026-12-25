"""Unit tests for v0.3.0 features: apt-get -s simulator, dpkg health, loop mounts, export."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from aexpack.backends.apt_backend import parse_dpkg_status_lines
from aexpack.backends.snap_backend import count_snap_loop_mounts
from aexpack.models import (
    AuditReport,
    CleanupCategory,
    CleanupItem,
    DiskPartitionInfo,
    PackageKind,
    PackageRecord,
    StorageBreakdown,
)
from aexpack.services.audit_service import read_disk_partitions
from aexpack.services.export_service import export_report_json, export_report_markdown, write_report
from aexpack.services.safety_engine import SafetyEngine, parse_apt_sim_removals


class TestV030Features(unittest.TestCase):
    def test_parse_apt_sim_removals_and_collateral_blocking(self) -> None:
        sim_out = (
            "NOTE: This is only a simulation!\n"
            "Purg libfoo [1.0]\n"
            "Remv my-extra-app [2.0]\n"
            "Remv gnome-shell [46.0]\n"
        )
        self.assertEqual(parse_apt_sim_removals(sim_out), ["gnome-shell", "libfoo", "my-extra-app"])

        engine = SafetyEngine(running_kernel="7.0.0-48-generic")
        pkg = PackageRecord(
            id="apt:libfoo",
            name="libfoo",
            backend="apt",
            version="1.0",
            kind=PackageKind.LIBRARY,
            storage=StorageBreakdown(active_bytes=100_000),
        )

        # Case 1: collateral pulls in critical `gnome-shell` -> MUST block uninstall!
        fake_crit = subprocess.CompletedProcess(args=["apt-get"], returncode=0, stdout=sim_out, stderr="")
        with mock.patch("aexpack.services.safety_engine.subprocess.run", return_value=fake_crit):
            plan = engine.build_package_uninstall_plan(pkg, purge_data=True, simulate_apt=True)
            self.assertEqual(plan.total_actions, 0)
            self.assertEqual(len(plan.blocked_items), 1)
            self.assertIn("gnome-shell", plan.blocked_items[0][1])

        # Case 2: collateral pulls in non-critical app -> allowed with explicit collateral_warnings
        sim_noncrit = "Purg libfoo [1.0]\nRemv my-extra-app [2.0]\n"
        fake_ok = subprocess.CompletedProcess(args=["apt-get"], returncode=0, stdout=sim_noncrit, stderr="")
        with mock.patch("aexpack.services.safety_engine.subprocess.run", return_value=fake_ok):
            plan2 = engine.build_package_uninstall_plan(pkg, purge_data=True, simulate_apt=True)
            self.assertEqual(plan2.total_actions, 1)
            self.assertEqual(len(plan2.collateral_warnings), 1)
            self.assertIn("my-extra-app", plan2.collateral_warnings[0])

    def test_dpkg_held_and_broken_parser(self) -> None:
        lines = [
            "bash\tinstall ok installed",
            "firefox\thold ok installed",
            "brokenpkg\tinstall ok half-configured",
            "halfpkg\tinstall reinstreq half-installed",
        ]
        held, broken = parse_dpkg_status_lines(lines)
        self.assertEqual(held, ["firefox"])
        self.assertEqual(broken, ["brokenpkg", "halfpkg"])

    def test_count_snap_loop_mounts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mounts = Path(tmp) / "mounts"
            mounts.write_text(
                "/dev/nvme0n1p2 / ext4 rw,relatime 0 0\n"
                "/dev/loop1 /snap/brave/723 squashfs ro,nodev 0 0\n"
                "/dev/loop2 /snap/core24/2322 squashfs ro,nodev 0 0\n"
                "/dev/loop3 /mnt/iso iso9660 ro 0 0\n",
                encoding="utf-8",
            )
            self.assertEqual(count_snap_loop_mounts(mounts), 2)

    def test_export_markdown_and_json_and_disk_partitions(self) -> None:
        parts = read_disk_partitions()
        self.assertGreaterEqual(len(parts), 1)
        self.assertEqual(parts[0].mount_point, "/")

        report = AuditReport(
            scanned_at=datetime(2026, 12, 25, 14, 45, 0),
            packages=[
                PackageRecord(
                    id="snap:brave",
                    name="brave",
                    backend="snap",
                    version="1.80",
                    storage=StorageBreakdown(active_bytes=240_000_000, obsolete_revisions_bytes=200_000_000),
                )
            ],
            cleanup_items=[
                CleanupItem(
                    item_id="snap:rev:brave:721",
                    backend="snap",
                    category=CleanupCategory.SNAP_OLD_REVISIONS,
                    title="brave (rev 721)",
                    subtitle="disabled",
                    size_bytes=200_000_000,
                    requires_root=True,
                    target_ref={"snap": "brave", "revision": "721"},
                )
            ],
            snap_loop_mounts=18,
            snap_refresh_retain=2,
            apt_held_packages=["custom-pkg"],
            disk_partitions=[DiskPartitionInfo("/", 256_000_000_000, 128_000_000_000, 128_000_000_000)],
        )

        md = export_report_markdown(report)
        self.assertIn("# AEXPack Storage & Package Audit Report", md)
        self.assertIn("`brave`", md)
        self.assertIn("custom-pkg", md)

        js = json.loads(export_report_json(report))
        self.assertEqual(js["summary"]["snap_loop_mounts"], 18)
        self.assertEqual(js["top_packages"][0]["name"], "brave")

        with tempfile.TemporaryDirectory() as tmp:
            md_path = Path(tmp) / "out.md"
            js_path = Path(tmp) / "out.json"
            write_report(report, md_path)
            write_report(report, js_path)
            self.assertIn("AEXPack Storage", md_path.read_text(encoding="utf-8"))
            self.assertEqual(json.loads(js_path.read_text(encoding="utf-8"))["summary"]["snap_packages"], 1)


if __name__ == "__main__":
    unittest.main()
