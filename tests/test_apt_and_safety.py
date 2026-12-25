"""Unit tests for APT kernel retention, SafetyEngine, Trash validation, and helper guards."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from aexpack.backends.apt_backend import identify_old_kernel_releases
from aexpack.helper import aexpack_helper
from aexpack.models import CleanupCategory, CleanupItem, PackageKind
from aexpack.services.safety_engine import SafetyEngine
from aexpack.services.trash_service import validate_user_snap_path


class TestAptKernelAndSafety(unittest.TestCase):
    def test_old_kernel_retention_preserves_running_and_newest(self) -> None:
        installed = {
            "7.0.0-44-generic",
            "7.0.0-46-generic",
            "7.0.0-48-generic",
            "7.0.0-50-generic",
        }
        # User is running -48, upgraded to -50 (not rebooted yet)
        old = identify_old_kernel_releases(installed, running_release="7.0.0-48-generic")
        self.assertEqual(old, {"7.0.0-44-generic", "7.0.0-46-generic"})

    def test_safety_engine_blocks_critical_and_splits_user_vs_root_plan(self) -> None:
        engine = SafetyEngine(running_kernel="7.0.0-48-generic")

        self.assertIsNotNone(engine.check_apt_protection("ubuntu-desktop"))
        self.assertIsNotNone(engine.check_apt_protection("linux-image-7.0.0-48-generic"))
        self.assertIsNone(engine.check_apt_protection("linux-image-7.0.0-44-generic"))
        self.assertIsNotNone(engine.check_snap_protection("snapd", PackageKind.SYSTEM, False))
        self.assertIsNotNone(engine.check_snap_protection("core24", PackageKind.BASE, False))
        self.assertIsNone(engine.check_snap_protection("core18", PackageKind.BASE, True))

        items = [
            CleanupItem(
                item_id="1",
                backend="snap",
                category=CleanupCategory.SNAP_ORPHAN_USER_DATA,
                title="~/snap/oldapp",
                subtitle="leftover",
                size_bytes=5000,
                requires_root=False,
                supports_trash=True,
                target_ref={"snap": "oldapp", "path": "/home/user/snap/oldapp"},
            ),
            CleanupItem(
                item_id="2",
                backend="snap",
                category=CleanupCategory.SNAP_OLD_REVISIONS,
                title="brave (rev 721)",
                subtitle="disabled",
                size_bytes=100_000,
                requires_root=True,
                target_ref={"snap": "brave", "revision": "721"},
            ),
            CleanupItem(
                item_id="3",
                backend="apt",
                category=CleanupCategory.APT_AUTOREMOVE,
                title="gnome-shell",
                subtitle="critical should be blocked",
                size_bytes=20_000,
                requires_root=True,
                target_ref={"apt_pkg": "gnome-shell"},
            ),
            CleanupItem(
                item_id="4",
                backend="apt",
                category=CleanupCategory.APT_AUTOREMOVE,
                title="libunused0",
                subtitle="safe to remove",
                size_bytes=15_000,
                requires_root=True,
                target_ref={"apt_pkg": "libunused0"},
            ),
        ]

        plan = engine.build_cleanup_plan(items, trash_user_data=True)
        self.assertEqual(len(plan.blocked_items), 1)
        self.assertEqual(plan.blocked_items[0][0], "gnome-shell")
        self.assertEqual(len(plan.user_actions), 1)
        self.assertTrue(plan.user_actions[0].use_trash)
        self.assertEqual(len(plan.privileged_actions), 2)  # snap rev + consolidated apt_remove
        self.assertEqual(plan.total_reclaimable_bytes, 120_000)

    def test_validate_user_snap_path_rejects_traversal_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "snap"
            root.mkdir()
            valid = root / "oldapp"
            valid.mkdir()
            outside = Path(tmp) / "outside"
            outside.mkdir()
            link = root / "sneaky"
            link.symlink_to(outside)

            self.assertEqual(validate_user_snap_path(valid, user_snap_root=root), valid.resolve())
            with self.assertRaises(ValueError):
                validate_user_snap_path(outside, user_snap_root=root)
            with self.assertRaises(ValueError):
                validate_user_snap_path(link, user_snap_root=root)

    def test_helper_defense_in_depth_guards(self) -> None:
        with self.assertRaises(PermissionError):
            aexpack_helper.execute_action(
                {"action_type": "apt_remove_packages", "target_ref": {"packages": ["systemd"]}}
            )
        with self.assertRaises(PermissionError):
            aexpack_helper.execute_action(
                {"action_type": "snap_remove_package", "target_ref": {"snap": "snapd"}}
            )
        with self.assertRaises(ValueError):
            aexpack_helper.execute_action(
                {"action_type": "snap_remove_revision", "target_ref": {"snap": "brave;rm -rf", "revision": "1"}}
            )
        with self.assertRaises(ValueError):
            aexpack_helper.execute_action({"action_type": "arbitrary_shell", "target_ref": {}})


if __name__ == "__main__":
    unittest.main()
