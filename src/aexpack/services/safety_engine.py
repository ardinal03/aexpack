"""Critical package protection, impact checks, and dry-run planning."""

from __future__ import annotations

import os
import re
import subprocess
from typing import Iterable, Optional

from aexpack.i18n import _
from aexpack.models import (
    AuditReport,
    CleanupCategory,
    CleanupItem,
    DryRunPlan,
    PackageKind,
    PackageRecord,
    PlannedAction,
)

CRITICAL_APT_PACKAGES = frozenset(
    {
        "apt",
        "apt-utils",
        "base-files",
        "base-passwd",
        "bash",
        "coreutils",
        "dash",
        "dbus",
        "dbus-daemon",
        "dbus-user-session",
        "dpkg",
        "gdm3",
        "gnome-session",
        "gnome-shell",
        "grub-common",
        "grub-efi-amd64",
        "grub-efi-amd64-signed",
        "grub-pc",
        "init",
        "libc6",
        "login",
        "mount",
        "mutter",
        "network-manager",
        "passwd",
        "policykit-1",
        "polkitd",
        "python3",
        "python3-apt",
        "python3-gi",
        "python3-minimal",
        "snapd",
        "sudo",
        "systemd",
        "systemd-sysv",
        "ubuntu-desktop",
        "ubuntu-desktop-minimal",
        "ubuntu-minimal",
        "ubuntu-standard",
        "util-linux",
        "xwayland",
    }
)

CRITICAL_SNAP_PACKAGES = frozenset({"snapd", "bare"})
APT_SIM_REMV_RE = re.compile(r"^(?:Remv|Purg)\s+([a-z0-9][a-z0-9+._-]*)\b")


def parse_apt_sim_removals(output: str) -> list[str]:
    """Extract package names that `apt-get -s` reports will be removed/purged."""
    removed: list[str] = []
    for line in output.splitlines():
        m = APT_SIM_REMV_RE.match(line.strip())
        if m:
            removed.append(m.group(1))
    return sorted(set(removed))


class SafetyEngine:
    """Enforces safe-by-default protection rules and generates dry-run execution plans."""

    def __init__(self, running_kernel: Optional[str] = None) -> None:
        self.running_kernel = running_kernel or os.uname().release

    def check_apt_protection(self, pkg_name: str) -> Optional[str]:
        if pkg_name in CRITICAL_APT_PACKAGES:
            return _("Critical system package protected by AEXPack")
        if self.running_kernel and pkg_name.endswith(self.running_kernel) and pkg_name.startswith("linux-"):
            return _("Active running Linux kernel ({rel})").format(rel=self.running_kernel)
        return None

    def check_snap_protection(
        self,
        snap_name: str,
        kind: PackageKind = PackageKind.APP,
        is_orphaned: bool = False,
    ) -> Optional[str]:
        if snap_name in CRITICAL_SNAP_PACKAGES:
            return _("Core Snap infrastructure protected by AEXPack")
        if kind == PackageKind.BASE and not is_orphaned:
            return _("Base Snap currently required by installed Snaps")
        if kind == PackageKind.KERNEL:
            return _("Snap system kernel package")
        return None

    def annotate_report(self, report: AuditReport) -> AuditReport:
        """Apply protection flags to all packages and cleanup items in a report."""
        for pkg in report.packages:
            if pkg.backend == "apt":
                reason = self.check_apt_protection(pkg.name)
            elif pkg.backend == "snap":
                reason = self.check_snap_protection(pkg.name, pkg.kind, pkg.is_orphaned)
            else:
                reason = None
            pkg.is_protected = reason is not None
            pkg.protection_reason = reason

        for item in report.cleanup_items:
            reason = self._check_cleanup_item_protection(item)
            item.is_protected = reason is not None
            item.protection_reason = reason
            if item.is_protected:
                item.selected_by_default = False
        return report

    def _check_cleanup_item_protection(self, item: CleanupItem) -> Optional[str]:
        if item.category in (CleanupCategory.APT_AUTOREMOVE, CleanupCategory.APT_OLD_KERNELS):
            pkg_name = str(item.target_ref.get("apt_pkg") or "")
            return self.check_apt_protection(pkg_name)
        if item.category == CleanupCategory.SNAP_ORPHAN_BASE_RUNTIME:
            snap_name = str(item.target_ref.get("snap") or "")
            if snap_name in CRITICAL_SNAP_PACKAGES:
                return _("Core Snap infrastructure protected by AEXPack")
        return None

    def simulate_apt_removal(
        self,
        packages: list[str],
        purge: bool = True,
    ) -> tuple[list[str], list[tuple[str, str]]]:
        """Run read-only `apt-get -s` to detect collateral reverse-dependencies.

        Returns (extra_removed_packages, blocked_critical_pairs).
        """
        if not packages:
            return [], []
        env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "LANG": "C"}
        cmd = ["apt-get", "-s", "purge" if purge else "remove", "--", *packages]
        try:
            proc = subprocess.run(
                cmd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return [], []

        simulated = parse_apt_sim_removals(proc.stdout)
        requested = set(packages)
        extra = [p for p in simulated if p not in requested]
        blocked: list[tuple[str, str]] = []
        for pkg in simulated:
            reason = self.check_apt_protection(pkg)
            if reason:
                blocked.append((pkg, reason))
        return extra, blocked

    def build_cleanup_plan(
        self,
        selected_items: Iterable[CleanupItem],
        trash_user_data: bool = True,
        simulate_apt: bool = True,
    ) -> DryRunPlan:
        """Convert selected CleanupItems into a validated DryRunPlan."""
        plan = DryRunPlan()
        autoremove_pkgs: list[str] = []
        autoremove_bytes = 0
        rc_pkgs: list[str] = []
        apt_cache_selected = False
        apt_cache_bytes = 0

        for item in selected_items:
            reason = item.protection_reason or self._check_cleanup_item_protection(item)
            if reason:
                plan.blocked_items.append((item.title, reason))
                continue

            est_bytes = item.size_bytes or 0

            if item.category == CleanupCategory.SNAP_ORPHAN_USER_DATA:
                action_verb = _("Move to Trash") if trash_user_data else _("Permanently delete")
                plan.user_actions.append(
                    PlannedAction(
                        action_type="trash_orphan_user_snap_dir" if trash_user_data else "delete_orphan_user_snap_dir",
                        description=f"{action_verb}: {item.title}",
                        target_ref=dict(item.target_ref),
                        estimated_bytes=est_bytes,
                        requires_root=False,
                        use_trash=trash_user_data,
                        source_item_id=item.item_id,
                    )
                )
            elif item.category == CleanupCategory.SNAP_OLD_REVISIONS:
                snap_name = item.target_ref["snap"]
                rev = item.target_ref["revision"]
                plan.privileged_actions.append(
                    PlannedAction(
                        action_type="snap_remove_revision",
                        description=_("Remove disabled Snap revision {name} (rev {rev})").format(
                            name=snap_name, rev=rev
                        ),
                        target_ref={"snap": snap_name, "revision": rev},
                        estimated_bytes=est_bytes,
                        requires_root=True,
                        source_item_id=item.item_id,
                    )
                )
            elif item.category == CleanupCategory.SNAP_SNAPSHOTS:
                set_id = item.target_ref["set_id"]
                plan.privileged_actions.append(
                    PlannedAction(
                        action_type="snap_forget_snapshot",
                        description=_("Forget Snap snapshot #{set_id}").format(set_id=set_id),
                        target_ref={"set_id": set_id},
                        estimated_bytes=est_bytes,
                        requires_root=True,
                        source_item_id=item.item_id,
                    )
                )
            elif item.category == CleanupCategory.SNAP_CACHE:
                plan.privileged_actions.append(
                    PlannedAction(
                        action_type="snap_clean_cache",
                        description=_("Clean /var/lib/snapd/cache"),
                        target_ref={"path": "/var/lib/snapd/cache"},
                        estimated_bytes=est_bytes,
                        requires_root=True,
                        source_item_id=item.item_id,
                    )
                )
            elif item.category == CleanupCategory.SNAP_ORPHAN_SYSTEM_DATA:
                snap_name = item.target_ref["snap"]
                plan.privileged_actions.append(
                    PlannedAction(
                        action_type="remove_orphan_system_snap_dir",
                        description=_("Remove orphaned system data /var/snap/{name}").format(name=snap_name),
                        target_ref={"snap": snap_name},
                        estimated_bytes=est_bytes,
                        requires_root=True,
                        source_item_id=item.item_id,
                    )
                )
            elif item.category == CleanupCategory.SNAP_ORPHAN_BASE_RUNTIME:
                snap_name = item.target_ref["snap"]
                plan.privileged_actions.append(
                    PlannedAction(
                        action_type="snap_remove_package",
                        description=_("Remove unused Snap runtime/base '{name}'").format(name=snap_name),
                        target_ref={"snap": snap_name, "purge": True},
                        estimated_bytes=est_bytes,
                        requires_root=True,
                        source_item_id=item.item_id,
                    )
                )
            elif item.category in (CleanupCategory.APT_AUTOREMOVE, CleanupCategory.APT_OLD_KERNELS):
                pkg_name = str(item.target_ref["apt_pkg"])
                autoremove_pkgs.append(pkg_name)
                autoremove_bytes += est_bytes
            elif item.category == CleanupCategory.APT_RESIDUAL_CONFIG:
                rc_pkgs.append(str(item.target_ref["apt_pkg"]))
            elif item.category == CleanupCategory.APT_CACHE:
                apt_cache_selected = True
                apt_cache_bytes += est_bytes
            elif item.category == CleanupCategory.FLATPAK_ORPHAN_USER_DATA:
                action_verb = _("Move to Trash") if trash_user_data else _("Permanently delete")
                plan.user_actions.append(
                    PlannedAction(
                        action_type="trash_orphan_user_flatpak_dir" if trash_user_data else "delete_orphan_user_flatpak_dir",
                        description=f"{action_verb}: {item.title}",
                        target_ref=dict(item.target_ref),
                        estimated_bytes=est_bytes,
                        requires_root=False,
                        use_trash=trash_user_data,
                        source_item_id=item.item_id,
                    )
                )
            elif item.category == CleanupCategory.FLATPAK_UNUSED_RUNTIMES:
                scope = str(item.target_ref.get("scope") or "system")
                act = PlannedAction(
                    action_type="flatpak_remove_package",
                    description=_("Remove unused Flatpak runtime '{name}'").format(name=item.title),
                    target_ref=dict(item.target_ref),
                    estimated_bytes=est_bytes,
                    requires_root=(scope != "user"),
                    source_item_id=item.item_id,
                )
                if scope == "user":
                    plan.user_actions.append(act)
                else:
                    plan.privileged_actions.append(act)

        # Consolidate APT operations for faster, atomic execution
        if autoremove_pkgs:
            unique_apt = sorted(set(autoremove_pkgs))
            extra_removed: list[str] = []
            sim_blocked: list[tuple[str, str]] = []
            if simulate_apt:
                extra_removed, sim_blocked = self.simulate_apt_removal(unique_apt, purge=True)

            if sim_blocked:
                for blk_pkg, blk_reason in sim_blocked:
                    plan.blocked_items.append(
                        (
                            ", ".join(unique_apt[:3]) + ("..." if len(unique_apt) > 3 else ""),
                            _("APT simulation blocked: would also remove protected '{pkg}' ({reason})").format(
                                pkg=blk_pkg, reason=blk_reason
                            ),
                        )
                    )
            else:
                if extra_removed:
                    plan.collateral_warnings.append(
                        _("APT removal will also remove {n} dependent package(s): {list}").format(
                            n=len(extra_removed),
                            list=", ".join(extra_removed[:8])
                            + ("..." if len(extra_removed) > 8 else ""),
                        )
                    )
                plan.privileged_actions.append(
                    PlannedAction(
                        action_type="apt_remove_packages",
                        description=_("Remove {count} unused APT / old kernel package(s): {preview}").format(
                            count=len(unique_apt),
                            preview=", ".join(unique_apt[:4])
                            + ("..." if len(unique_apt) > 4 else ""),
                        ),
                        target_ref={"packages": unique_apt, "purge": True},
                        estimated_bytes=autoremove_bytes,
                        requires_root=True,
                    )
                )

        if rc_pkgs:
            plan.privileged_actions.append(
                PlannedAction(
                    action_type="apt_purge_rc",
                    description=_("Purge residual configs for {count} APT package(s)").format(count=len(rc_pkgs)),
                    target_ref={"packages": sorted(set(rc_pkgs))},
                    estimated_bytes=0,
                    requires_root=True,
                )
            )

        if apt_cache_selected:
            plan.privileged_actions.append(
                PlannedAction(
                    action_type="apt_clean_cache",
                    description=_("Clean APT .deb cache (/var/cache/apt/archives)"),
                    target_ref={"mode": "clean"},
                    estimated_bytes=apt_cache_bytes,
                    requires_root=True,
                )
            )

        return plan

    def build_package_uninstall_plan(
        self,
        pkg: PackageRecord,
        purge_data: bool = False,
        trash_user_data: bool = True,
        simulate_apt: bool = True,
    ) -> DryRunPlan:
        """Build a validated DryRunPlan for removing a single installed package."""
        plan = DryRunPlan()
        if pkg.is_protected:
            plan.blocked_items.append((pkg.name, pkg.protection_reason or _("Protected system package")))
            return plan

        if pkg.backend == "snap":
            plan.privileged_actions.append(
                PlannedAction(
                    action_type="snap_remove_package",
                    description=_("Uninstall Snap '{name}'{purge}").format(
                        name=pkg.name, purge=_(" (purge snapshot)") if purge_data else ""
                    ),
                    target_ref={"snap": pkg.name, "purge": purge_data},
                    estimated_bytes=pkg.storage.active_bytes + pkg.storage.obsolete_revisions_bytes,
                    requires_root=True,
                )
            )
            if purge_data and pkg.user_data_path:
                plan.user_actions.append(
                    PlannedAction(
                        action_type="trash_orphan_user_snap_dir" if trash_user_data else "delete_orphan_user_snap_dir",
                        description=(
                            _("Move user data to Trash: {path}")
                            if trash_user_data
                            else _("Delete user data: {path}")
                        ).format(path=pkg.user_data_path),
                        target_ref={"snap": pkg.name, "path": pkg.user_data_path},
                        estimated_bytes=pkg.storage.user_data_bytes,
                        requires_root=False,
                        use_trash=trash_user_data,
                    )
                )
        elif pkg.backend == "flatpak":
            scope = pkg.revisions[0].status if pkg.revisions else "system"
            act = PlannedAction(
                action_type="flatpak_remove_package",
                description=_("Uninstall Flatpak '{name}'").format(name=pkg.name),
                target_ref={"app_id": pkg.name, "scope": scope},
                estimated_bytes=pkg.storage.active_bytes,
                requires_root=(scope != "user"),
            )
            if scope == "user":
                plan.user_actions.append(act)
            else:
                plan.privileged_actions.append(act)
            if purge_data and pkg.user_data_path:
                plan.user_actions.append(
                    PlannedAction(
                        action_type="trash_orphan_user_flatpak_dir" if trash_user_data else "delete_orphan_user_flatpak_dir",
                        description=(
                            _("Move user data to Trash: {path}")
                            if trash_user_data
                            else _("Delete user data: {path}")
                        ).format(path=pkg.user_data_path),
                        target_ref={"app_id": pkg.name, "path": pkg.user_data_path},
                        estimated_bytes=pkg.storage.user_data_bytes,
                        requires_root=False,
                        use_trash=trash_user_data,
                    )
                )
        else:
            extra_removed: list[str] = []
            sim_blocked: list[tuple[str, str]] = []
            if simulate_apt:
                extra_removed, sim_blocked = self.simulate_apt_removal([pkg.name], purge=purge_data)

            if sim_blocked:
                for blk_pkg, blk_reason in sim_blocked:
                    plan.blocked_items.append(
                        (
                            pkg.name,
                            _("Cannot uninstall '{name}': would also remove protected '{pkg}' ({reason})").format(
                                name=pkg.name, pkg=blk_pkg, reason=blk_reason
                            ),
                        )
                    )
                return plan

            if extra_removed:
                plan.collateral_warnings.append(
                    _("Uninstalling '{name}' will also remove {n} dependent package(s): {list}").format(
                        name=pkg.name,
                        n=len(extra_removed),
                        list=", ".join(extra_removed[:10])
                        + ("..." if len(extra_removed) > 10 else ""),
                    )
                )

            plan.privileged_actions.append(
                PlannedAction(
                    action_type="apt_remove_packages",
                    description=_("Uninstall APT package '{name}'{purge}").format(
                        name=pkg.name, purge=_(" (purge configs)") if purge_data else ""
                    ),
                    target_ref={"packages": [pkg.name], "purge": purge_data},
                    estimated_bytes=pkg.storage.active_bytes,
                    requires_root=True,
                )
            )

        return plan
