"""Unit tests for SnapBackend analysis (revisions, orphan bases/runtimes, snapshots, orphan dirs)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aexpack.backends.snap_backend import SnapBackend
from aexpack.models import CleanupCategory


class TestSnapBackendAnalysis(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.user_snap = self.root / "home_snap"
        self.sys_snap = self.root / "var_snap"
        self.cache_dir = self.root / "snapd_cache"
        self.user_snap.mkdir()
        self.sys_snap.mkdir()
        self.cache_dir.mkdir()

        # Installed app user data
        (self.user_snap / "brave").mkdir()
        (self.user_snap / "brave" / "profile.dat").write_bytes(b"x" * 4096)

        # Orphaned user data (uninstalled snap)
        (self.user_snap / "old-editor").mkdir()
        (self.user_snap / "old-editor" / "leftover.bin").write_bytes(b"y" * 8192)

        # Orphaned system data (uninstalled snap)
        (self.sys_snap / "old-editor").mkdir()
        (self.sys_snap / "old-editor" / "sys.db").write_bytes(b"z" * 4096)

        # Cache file
        (self.cache_dir / "blob1").write_bytes(b"c" * 4096)

        self.backend = SnapBackend(
            user_snap_dir=self.user_snap,
            system_snap_dir=self.sys_snap,
            snap_cache_dir=self.cache_dir,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_detects_obsolete_revisions_orphans_snapshots_and_dirs(self) -> None:
        all_snaps = [
            {
                "name": "brave",
                "revision": "723",
                "version": "1.80",
                "status": "active",
                "type": "app",
                "base": "core22",
                "installed-size": 240_000_000,
                "apps": [{"name": "brave"}],
            },
            {
                "name": "brave",
                "revision": "721",
                "version": "1.79",
                "status": "installed",
                "type": "app",
                "base": "core22",
                "installed-size": 235_000_000,
                "apps": [{"name": "brave"}],
            },
            {
                "name": "core22",
                "revision": "100",
                "version": "20260101",
                "status": "active",
                "type": "base",
                "installed-size": 70_000_000,
                "apps": [],
            },
            {
                "name": "core18",
                "revision": "50",
                "version": "20240101",
                "status": "active",
                "type": "base",
                "installed-size": 55_000_000,
                "apps": [],
            },
            {
                "name": "gnome-42-2204",
                "revision": "263",
                "version": "0+git",
                "status": "active",
                "type": "app",
                "base": "core22",
                "installed-size": 500_000_000,
                "apps": [],
            },
            {
                "name": "gnome-3-38-2004",
                "revision": "143",
                "version": "0+git",
                "status": "active",
                "type": "app",
                "base": "core22",
                "installed-size": 350_000_000,
                "apps": [],
            },
            {
                "name": "snapd",
                "revision": "999",
                "version": "2.70",
                "status": "active",
                "type": "snapd",
                "installed-size": 35_000_000,
                "apps": [],
            },
        ]

        connections = {
            "slots": [
                {"snap": "gnome-42-2204", "slot": "gnome-42-2204", "interface": "content"},
                {"snap": "gnome-3-38-2004", "slot": "gnome-3-38-2004", "interface": "content"},
            ],
            "established": [
                {
                    "slot": {"snap": "gnome-42-2204", "slot": "gnome-42-2204"},
                    "plug": {"snap": "brave", "plug": "gnome-42-2204"},
                    "interface": "content",
                }
            ],
        }

        snapshots = [
            {
                "id": 1,
                "snapshots": [
                    {
                        "set": 1,
                        "snap": "firefox",
                        "size": 22_000_000,
                        "time": "2026-12-17T17:50:04+07:00",
                        "auto": True,
                    }
                ],
            }
        ]

        pkgs, items = self.backend.analyze_snap_state(all_snaps, connections, snapshots)
        pkg_map = {p.name: p for p in pkgs}

        # Brave has active + obsolete revision + user data
        brave = pkg_map["brave"]
        self.assertTrue(brave.has_obsolete_revisions)
        self.assertEqual(brave.storage.active_bytes, 240_000_000)
        self.assertEqual(brave.storage.obsolete_revisions_bytes, 235_000_000)
        self.assertGreater(brave.storage.user_data_bytes, 0)

        # core18 and gnome-3-38-2004 are orphaned; core22 and gnome-42-2204 are NOT
        self.assertTrue(pkg_map["core18"].is_orphaned)
        self.assertTrue(pkg_map["gnome-3-38-2004"].is_orphaned)
        self.assertFalse(pkg_map["core22"].is_orphaned)
        self.assertFalse(pkg_map["gnome-42-2204"].is_orphaned)
        self.assertFalse(pkg_map["snapd"].is_orphaned)

        by_cat: dict[CleanupCategory, list] = {}
        for item in items:
            by_cat.setdefault(item.category, []).append(item)

        self.assertEqual(len(by_cat[CleanupCategory.SNAP_OLD_REVISIONS]), 1)
        self.assertEqual(by_cat[CleanupCategory.SNAP_OLD_REVISIONS][0].target_ref["revision"], "721")

        orphan_runtimes = {i.target_ref["snap"] for i in by_cat[CleanupCategory.SNAP_ORPHAN_BASE_RUNTIME]}
        self.assertEqual(orphan_runtimes, {"core18", "gnome-3-38-2004"})

        self.assertEqual(len(by_cat[CleanupCategory.SNAP_SNAPSHOTS]), 1)
        self.assertEqual(by_cat[CleanupCategory.SNAP_SNAPSHOTS][0].size_bytes, 22_000_000)

        self.assertEqual(len(by_cat[CleanupCategory.SNAP_ORPHAN_USER_DATA]), 1)
        self.assertTrue(by_cat[CleanupCategory.SNAP_ORPHAN_USER_DATA][0].supports_trash)
        self.assertFalse(by_cat[CleanupCategory.SNAP_ORPHAN_USER_DATA][0].requires_root)

        self.assertEqual(len(by_cat[CleanupCategory.SNAP_ORPHAN_SYSTEM_DATA]), 1)
        self.assertTrue(by_cat[CleanupCategory.SNAP_ORPHAN_SYSTEM_DATA][0].requires_root)

        self.assertEqual(len(by_cat[CleanupCategory.SNAP_CACHE]), 1)
        self.assertGreater(by_cat[CleanupCategory.SNAP_CACHE][0].size_bytes, 0)


if __name__ == "__main__":
    unittest.main()
