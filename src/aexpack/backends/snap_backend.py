"""Read-only Snap backend adapter using /run/snapd.socket and host directories."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Optional

from aexpack.backends.base import BackendAdapter
from aexpack.backends.snap_socket import SnapdError, SnapdSocketClient
from aexpack.i18n import _
from aexpack.models import (
    CleanupCategory,
    CleanupItem,
    PackageKind,
    PackageRecord,
    RevisionInfo,
    RiskLevel,
    StorageBreakdown,
    UpdateItem,
)
from aexpack.utils.formatting import dir_size_safe, format_bytes

RUNTIME_CONTENT_PREFIXES = (
    "gnome-",
    "mesa-",
    "gtk-",
    "kf5-",
    "kf6-",
    "qt5-",
    "qt6-",
    "wine-platform-",
    "ffmpeg-",
    "gpu-",
)

ALWAYS_PROTECTED_SNAPS = frozenset({"snapd", "bare"})
SNAP_CGROUP_RE = re.compile(r"snap\.([a-z0-9][a-z0-9-]*)\.")
SNAP_CMD_RE = re.compile(r"/snap/([a-z0-9][a-z0-9-]*)/")


def count_snap_loop_mounts(mounts_path: Path = Path("/proc/mounts")) -> int:
    """Count active squashfs loop mounts belonging to Snaps (read-only)."""
    if not mounts_path.is_file():
        return 0
    count = 0
    try:
        for line in mounts_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[0].startswith("/dev/loop") and parts[1].startswith("/snap/"):
                count += 1
    except OSError:
        return 0
    return count


def detect_running_snaps(proc_root: Path = Path("/proc")) -> set[str]:
    """Best-effort unprivileged detection of currently running Snap apps via /proc."""
    running: set[str] = set()
    if not proc_root.is_dir():
        return running
    try:
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                cgroup = (entry / "cgroup").read_text(encoding="utf-8", errors="ignore")
                for m in SNAP_CGROUP_RE.finditer(cgroup):
                    running.add(m.group(1))
            except OSError:
                pass
            try:
                cmdline = (entry / "cmdline").read_bytes().decode("utf-8", errors="ignore")
                for m in SNAP_CMD_RE.finditer(cmdline):
                    running.add(m.group(1))
            except OSError:
                pass
    except OSError:
        pass
    return running


class SnapBackend(BackendAdapter):
    """Inspects Snap packages, revisions, snapshots, orphaned data, and orphaned runtimes."""

    name = "snap"

    def __init__(
        self,
        client: Optional[SnapdSocketClient] = None,
        user_snap_dir: Optional[Path] = None,
        system_snap_dir: Path = Path("/var/snap"),
        snap_cache_dir: Path = Path("/var/lib/snapd/cache"),
    ) -> None:
        self.client = client or SnapdSocketClient()
        self.user_snap_dir = user_snap_dir or (Path.home() / "snap")
        self.system_snap_dir = system_snap_dir
        self.snap_cache_dir = snap_cache_dir
        self.refresh_retain: Optional[int] = None
        self.loop_mounts: int = 0
        self.refresh_last: Optional[str] = None
        self.refresh_next: Optional[str] = None
        self.held_snaps: list[str] = []
        self.running_snaps: set[str] = set()

    def is_available(self) -> bool:
        return self.client.is_available()

    def scan(self) -> tuple[list[PackageRecord], list[CleanupItem], list[UpdateItem], list[str]]:
        if not self.is_available():
            return [], [], [], [_("snapd socket is not available on this system.")]

        warnings: list[str] = []

        try:
            all_snaps_raw = self.client.get_json("/v2/snaps?select=all").get("result") or []
        except SnapdError as exc:
            return [], [], [], [f"Failed to query snapd installed snaps: {exc}"]

        try:
            connections_raw = self.client.get_json("/v2/connections").get("result") or {}
        except SnapdError as exc:
            connections_raw = {}
            warnings.append(f"Could not read snap connections: {exc}")

        try:
            snapshots_raw = self.client.get_json("/v2/snapshots").get("result") or []
        except SnapdError as exc:
            snapshots_raw = []
            warnings.append(f"Could not read snap snapshots: {exc}")

        self.refresh_retain = self._read_refresh_retain()
        self._read_system_refresh_schedule()
        self.loop_mounts = count_snap_loop_mounts()
        self.running_snaps = detect_running_snaps()
        self.held_snaps = sorted(
            {
                str(s.get("name"))
                for s in all_snaps_raw
                if s.get("status") == "active" and s.get("hold") and s.get("name")
            }
        )
        updates = self._scan_updates(all_snaps_raw, warnings)

        packages, cleanup_items = self.analyze_snap_state(
            all_snaps_raw=all_snaps_raw,
            connections_raw=connections_raw,
            snapshots_raw=snapshots_raw,
            running_snaps=self.running_snaps,
        )
        return packages, cleanup_items, updates, warnings

    def _read_system_refresh_schedule(self) -> None:
        try:
            info = self.client.get_json("/v2/system-info").get("result") or {}
            refresh = info.get("refresh") or {}
            self.refresh_last = refresh.get("last")
            self.refresh_next = refresh.get("next")
        except SnapdError:
            self.refresh_last = None
            self.refresh_next = None

    def _read_refresh_retain(self) -> Optional[int]:
        try:
            res = self.client.get_json("/v2/snaps/system/conf?keys=refresh.retain").get("result") or {}
            val = res.get("refresh.retain")
            if val is not None:
                return int(val)
        except (SnapdError, ValueError, TypeError):
            pass
        return 2  # Ubuntu snapd default

    def _scan_updates(self, all_snaps_raw: list[dict[str, Any]], warnings: list[str]) -> list[UpdateItem]:
        active_by_name = {
            s.get("name"): s for s in all_snaps_raw if s.get("status") == "active" and s.get("name")
        }
        try:
            refresh_list = self.client.get_json("/v2/find?select=refresh", timeout=6.0).get("result") or []
        except SnapdError as exc:
            warnings.append(f"Could not check Snap updates: {exc}")
            return []

        updates: list[UpdateItem] = []
        for item in refresh_list:
            name = item.get("name")
            if not name:
                continue
            current = active_by_name.get(name, {})
            curr_ver = f"{current.get('version', '?')} (rev {current.get('revision', '?')})"
            target_ver = f"{item.get('version', '?')} (rev {item.get('revision', '?')})"
            updates.append(
                UpdateItem(
                    id=f"snap:{name}",
                    name=name,
                    backend="snap",
                    current_version=curr_ver,
                    target_version=target_ver,
                    summary=item.get("summary") or current.get("summary") or "",
                    download_bytes=item.get("download-size"),
                    channel=item.get("channel") or current.get("channel") or "",
                )
            )
        return updates

    def analyze_snap_state(
        self,
        all_snaps_raw: list[dict[str, Any]],
        connections_raw: dict[str, Any],
        snapshots_raw: list[dict[str, Any]],
        running_snaps: Optional[set[str]] = None,
    ) -> tuple[list[PackageRecord], list[CleanupItem]]:
        """Pure analysis of snapd payloads + host directories (testable with fixtures)."""
        active_running = running_snaps or set()
        grouped: dict[str, list[dict[str, Any]]] = {}
        for entry in all_snaps_raw:
            name = entry.get("name")
            if not name:
                continue
            grouped.setdefault(name, []).append(entry)

        established = connections_raw.get("established") or []
        slots = connections_raw.get("slots") or []

        # Map content slot providers and active consumers
        content_providers: set[str] = set()
        for slot in slots:
            if slot.get("interface") == "content" and slot.get("snap"):
                content_providers.add(slot["snap"])

        slot_consumers: dict[str, set[str]] = {}
        snap_relations: dict[str, set[str]] = {}
        for conn in established:
            slot_snap = (conn.get("slot") or {}).get("snap")
            plug_snap = (conn.get("plug") or {}).get("snap")
            iface = conn.get("interface")
            if slot_snap and plug_snap and slot_snap != plug_snap:
                if iface == "content":
                    slot_consumers.setdefault(slot_snap, set()).add(plug_snap)
                if slot_snap != "snapd":
                    snap_relations.setdefault(plug_snap, set()).add(slot_snap)
                    snap_relations.setdefault(slot_snap, set()).add(plug_snap)

        # Active snaps and base references
        active_snaps: dict[str, dict[str, Any]] = {}
        base_consumers: dict[str, set[str]] = {}
        for name, entries in grouped.items():
            active = next((e for e in entries if e.get("status") == "active"), entries[0])
            active_snaps[name] = active

        for name, active in active_snaps.items():
            snap_type = active.get("type", "app")
            if snap_type in ("snapd", "base"):
                continue
            base = active.get("base") or "core"
            base_consumers.setdefault(base, set()).add(name)
            snap_relations.setdefault(name, set()).add(base)
            snap_relations.setdefault(base, set()).add(name)

        packages: list[PackageRecord] = []
        cleanup_items: list[CleanupItem] = []

        for name, entries in sorted(grouped.items()):
            active_entry = next((e for e in entries if e.get("status") == "active"), entries[0])
            revisions: list[RevisionInfo] = []
            active_bytes = 0
            obsolete_bytes = 0

            for entry in entries:
                is_active = entry.get("status") == "active"
                rev_size = int(entry.get("installed-size") or 0)
                rev_id = str(entry.get("revision") or "")
                rev_info = RevisionInfo(
                    revision=rev_id,
                    version=str(entry.get("version") or ""),
                    active=is_active,
                    size_bytes=rev_size,
                    channel=str(entry.get("channel") or ""),
                    status=str(entry.get("status") or ""),
                )
                revisions.append(rev_info)
                if is_active:
                    active_bytes += rev_size
                else:
                    obsolete_bytes += rev_size
                    cleanup_items.append(
                        CleanupItem(
                            item_id=f"snap:rev:{name}:{rev_id}",
                            backend="snap",
                            category=CleanupCategory.SNAP_OLD_REVISIONS,
                            title=f"{name} (rev {rev_id})",
                            subtitle=_("Disabled revision {version} — inactive copy").format(
                                version=rev_info.version or "?"
                            ),
                            size_bytes=rev_size,
                            requires_root=True,
                            target_ref={"snap": name, "revision": rev_id},
                            risk_level=RiskLevel.SAFE,
                            selected_by_default=True,
                        )
                    )

            user_dir = self.user_snap_dir / name
            system_dir = self.system_snap_dir / name
            user_bytes, _user_partial = dir_size_safe(user_dir)
            sys_bytes, sys_partial = dir_size_safe(system_dir)

            snap_type = str(active_entry.get("type") or "app")
            apps = active_entry.get("apps") or []
            is_content_runtime = (
                name in content_providers
                and (len(apps) == 0 or name.startswith(RUNTIME_CONTENT_PREFIXES))
            )

            if snap_type == "snapd":
                kind = PackageKind.SYSTEM
            elif snap_type == "base":
                kind = PackageKind.BASE
            elif snap_type == "kernel":
                kind = PackageKind.KERNEL
            elif is_content_runtime:
                kind = PackageKind.RUNTIME
            else:
                kind = PackageKind.APP

            # Orphan base / runtime detection (conservative: zero active consumers)
            is_orphaned = False
            if name not in ALWAYS_PROTECTED_SNAPS:
                if snap_type == "base":
                    consumers = base_consumers.get(name, set())
                    if len(consumers) == 0:
                        is_orphaned = True
                elif is_content_runtime:
                    consumers = slot_consumers.get(name, set())
                    if len(consumers) == 0:
                        is_orphaned = True

            storage = StorageBreakdown(
                active_bytes=active_bytes,
                obsolete_revisions_bytes=obsolete_bytes,
                user_data_bytes=user_bytes,
                system_data_bytes=sys_bytes,
                system_data_partial=sys_partial,
            )

            record = PackageRecord(
                id=f"snap:{name}",
                name=name,
                backend="snap",
                version=str(active_entry.get("version") or ""),
                summary=str(active_entry.get("summary") or active_entry.get("description") or "").splitlines()[0]
                if (active_entry.get("summary") or active_entry.get("description"))
                else "",
                kind=kind,
                install_reason="auto" if kind in (PackageKind.BASE, PackageKind.RUNTIME, PackageKind.SYSTEM) else "manual",
                channel=str(active_entry.get("channel") or ""),
                base_snap=active_entry.get("base"),
                is_orphaned=is_orphaned,
                is_running=(name in active_running and kind == PackageKind.APP),
                is_held=bool(active_entry.get("hold")),
                revisions=sorted(revisions, key=lambda r: (not r.active, r.revision)),
                storage=storage,
                related_packages=sorted(snap_relations.get(name, set())),
                user_data_path=str(user_dir) if user_dir.exists() else None,
                system_data_path=str(system_dir) if system_dir.exists() else None,
            )
            packages.append(record)

            if is_orphaned:
                role_label = _("base snap") if kind == PackageKind.BASE else _("runtime/content snap")
                cleanup_items.append(
                    CleanupItem(
                        item_id=f"snap:orphan_runtime:{name}",
                        backend="snap",
                        category=CleanupCategory.SNAP_ORPHAN_BASE_RUNTIME,
                        title=name,
                        subtitle=_("Unused {role} — no active Snap depends on it").format(role=role_label),
                        size_bytes=storage.total_bytes,
                        requires_root=True,
                        target_ref={"snap": name},
                        risk_level=RiskLevel.CAUTION,
                        selected_by_default=False,
                    )
                )

        # Snap snapshots (read-only metadata & size via /v2/snapshots)
        for snap_set in snapshots_raw:
            set_id = str(snap_set.get("id") or "")
            items_in_set = snap_set.get("snapshots") or []
            if not set_id or not items_in_set:
                continue
            total_size = sum(int(s.get("size") or 0) for s in items_in_set)
            snap_names = sorted({str(s.get("snap") or "") for s in items_in_set if s.get("snap")})
            auto_tag = _("auto") if any(s.get("auto") for s in items_in_set) else _("manual")
            timestamp = str(items_in_set[0].get("time") or "")[:10]
            cleanup_items.append(
                CleanupItem(
                    item_id=f"snap:snapshot:{set_id}",
                    backend="snap",
                    category=CleanupCategory.SNAP_SNAPSHOTS,
                    title=_("Snapshot #{set_id}: {snaps}").format(
                        set_id=set_id, snaps=", ".join(snap_names) or "unknown"
                    ),
                    subtitle=_("Saved {date} ({kind}) — {size}").format(
                        date=timestamp or "unknown", kind=auto_tag, size=format_bytes(total_size)
                    ),
                    size_bytes=total_size,
                    requires_root=True,
                    target_ref={"set_id": set_id, "snaps": snap_names},
                    risk_level=RiskLevel.CAUTION,
                    selected_by_default=False,
                )
            )

        # Orphaned ~/snap/<pkg> user data directories
        installed_names = set(grouped.keys())
        if self.user_snap_dir.is_dir():
            try:
                for entry in sorted(self.user_snap_dir.iterdir()):
                    if not entry.is_dir() or entry.is_symlink():
                        continue
                    if entry.name not in installed_names:
                        size_bytes, _orphan_partial = dir_size_safe(entry)
                        cleanup_items.append(
                            CleanupItem(
                                item_id=f"snap:orphan_user:{entry.name}",
                                backend="snap",
                                category=CleanupCategory.SNAP_ORPHAN_USER_DATA,
                                title=f"~/snap/{entry.name}",
                                subtitle=_("Leftover user data from uninstalled Snap '{name}'").format(
                                    name=entry.name
                                ),
                                size_bytes=size_bytes,
                                requires_root=False,
                                supports_trash=True,
                                target_ref={"snap": entry.name, "path": str(entry)},
                                risk_level=RiskLevel.SAFE,
                                selected_by_default=True,
                            )
                        )
            except OSError:
                pass

        # Orphaned /var/snap/<pkg> system data directories
        if self.system_snap_dir.is_dir():
            try:
                for entry in sorted(self.system_snap_dir.iterdir()):
                    if not entry.is_dir() or entry.is_symlink():
                        continue
                    if entry.name not in installed_names:
                        size_bytes, partial = dir_size_safe(entry)
                        subtitle = _("Leftover system data from uninstalled Snap '{name}'").format(
                            name=entry.name
                        )
                        if partial:
                            subtitle += " (" + _("partial size; root required for full scan") + ")"
                        cleanup_items.append(
                            CleanupItem(
                                item_id=f"snap:orphan_system:{entry.name}",
                                backend="snap",
                                category=CleanupCategory.SNAP_ORPHAN_SYSTEM_DATA,
                                title=f"/var/snap/{entry.name}",
                                subtitle=subtitle,
                                size_bytes=size_bytes,
                                requires_root=True,
                                target_ref={"snap": entry.name, "path": str(entry)},
                                risk_level=RiskLevel.SAFE,
                                selected_by_default=True,
                            )
                        )
            except OSError:
                pass

        # Protected /var/lib/snapd/cache entry (zero-prompt startup!)
        if self.snap_cache_dir.exists():
            can_read = os.access(self.snap_cache_dir, os.R_OK | os.X_OK)
            if can_read:
                cache_bytes, _cache_partial = dir_size_safe(self.snap_cache_dir)
                cleanup_items.append(
                    CleanupItem(
                        item_id="snap:cache:snapd",
                        backend="snap",
                        category=CleanupCategory.SNAP_CACHE,
                        title="/var/lib/snapd/cache",
                        subtitle=_("Cached Snap download blobs"),
                        size_bytes=cache_bytes,
                        requires_root=True,
                        requires_privileged_scan=False,
                        target_ref={"path": str(self.snap_cache_dir)},
                        risk_level=RiskLevel.SAFE,
                        selected_by_default=cache_bytes > 0,
                    )
                )
            else:
                cleanup_items.append(
                    CleanupItem(
                        item_id="snap:cache:snapd",
                        backend="snap",
                        category=CleanupCategory.SNAP_CACHE,
                        title="/var/lib/snapd/cache",
                        subtitle=_("Protected system cache (root permission required to measure size)"),
                        size_bytes=None,
                        requires_root=True,
                        requires_privileged_scan=True,
                        target_ref={"path": str(self.snap_cache_dir)},
                        risk_level=RiskLevel.SAFE,
                        selected_by_default=False,
                    )
                )

        return packages, cleanup_items
