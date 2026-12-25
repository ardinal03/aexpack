#!/usr/bin/env python3
"""AEXPack privileged maintenance helper invoked via PolicyKit (pkexec).

Reads a strict JSON payload from stdin:
    {"actions": [{"action_type": "...", "target_ref": {...}, "description": "..."}]}

Writes newline-delimited JSON progress events to stdout.
Never executes arbitrary shell commands from untrusted inputs.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SNAP_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SNAP_REV_RE = re.compile(r"^[0-9]{1,12}$")
APT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+._-]{0,127}$")
FLATPAK_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}(?:/[A-Za-z0-9][A-Za-z0-9_.-]{0,63}){0,3}$")

SAFE_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
MAX_PAYLOAD_BYTES = 1_048_576  # 1 MiB cap on stdin JSON
MAX_ACTIONS_PER_BATCH = 500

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


def emit(event: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def _dir_stats(path: Path) -> tuple[int, int]:
    total_bytes = 0
    file_count = 0
    if not path.is_dir():
        return 0, 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for fname in files:
            fpath = Path(root) / fname
            try:
                if fpath.is_symlink():
                    continue
                st = fpath.stat(follow_symlinks=False)
                blocks = getattr(st, "st_blocks", 0)
                total_bytes += blocks * 512 if blocks > 0 else st.st_size
                file_count += 1
            except OSError:
                continue
    return total_bytes, file_count


def _assert_safe_apt_removal(packages: list[str]) -> None:
    running_kernel = os.uname().release
    for pkg in packages:
        if not APT_NAME_RE.match(pkg):
            raise ValueError(f"Invalid APT package name: {pkg}")
        if pkg in CRITICAL_APT_PACKAGES:
            raise PermissionError(f"Refused to remove critical APT package: {pkg}")
        if pkg.startswith("linux-") and pkg.endswith(running_kernel):
            raise PermissionError(f"Refused to remove active running kernel package: {pkg}")


def _assert_safe_snap_name(name: str, allow_protected: bool = False) -> None:
    if not SNAP_NAME_RE.match(name):
        raise ValueError(f"Invalid Snap name: {name}")
    if not allow_protected and name in CRITICAL_SNAP_PACKAGES:
        raise PermissionError(f"Refused to remove protected Snap: {name}")


def _sanitized_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal, sanitized environment for privileged subprocesses."""
    env = {
        "PATH": SAFE_PATH,
        "LC_ALL": "C",
        "LANG": "C",
        "HOME": "/root",
    }
    if extra_env:
        env.update(extra_env)
    return env


def _run_cmd(
    cmd: list[str],
    extra_env: dict[str, str] | None = None,
    step: int = 0,
    total: int = 0,
) -> str:
    """Run a privileged command with sanitized env, DEVNULL stdin, and live line streaming."""
    env = _sanitized_env(extra_env)
    tail_lines: list[str] = []
    with subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    ) as proc:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.replace("\r", "\n").strip()
            if not line:
                continue
            for sub in line.splitlines():
                clean = sub.strip()
                if not clean:
                    continue
                tail_lines.append(clean)
                if len(tail_lines) > 40:
                    tail_lines.pop(0)
                emit({"event": "log", "step": step, "total": total, "message": clean})
        returncode = proc.wait()
    if returncode != 0:
        snippet = "\n".join(tail_lines[-12:])
        raise RuntimeError(f"Command {' '.join(cmd)} failed (exit {returncode}): {snippet}")
    return "\n".join(tail_lines)


APT_NONINTERACTIVE_FLAGS = [
    "-o",
    "Dpkg::Options::=--force-confdef",
    "-o",
    "Dpkg::Options::=--force-confold",
    "-o",
    "Acquire::Retries=3",
]


def _get_installed_snap_names() -> set[str]:
    """Query installed Snap names fail-closed (raises if snapd query fails)."""
    proc = subprocess.run(
        ["snap", "list", "--all"],
        capture_output=True,
        text=True,
        env=_sanitized_env(),
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Unable to verify installed snaps (fail-closed): {(proc.stderr or proc.stdout).strip()}"
        )
    names: set[str] = set()
    for line in proc.stdout.splitlines()[1:]:
        parts = line.split()
        if parts:
            names.add(parts[0])
    return names


def _assert_snap_revision_is_disabled(name: str, rev: str) -> None:
    """Verify fail-closed that the specified Snap revision is disabled (never active)."""
    proc = subprocess.run(
        ["snap", "list", "--all", "--", name],
        capture_output=True,
        text=True,
        env=_sanitized_env(),
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Unable to verify Snap revision state (fail-closed): {(proc.stderr or proc.stdout).strip()}"
        )
    for line in proc.stdout.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 6 and parts[0] == name and parts[2] == rev:
            notes = parts[5].split(",")
            if "disabled" in notes:
                return
            raise PermissionError(f"Refused to remove active/non-disabled revision {name} (rev {rev})")
    raise ValueError(f"Snap revision {name} (rev {rev}) not found")


def _assert_apt_packages_are_rc(packages: list[str]) -> None:
    """Verify fail-closed that every package is in dpkg residual-config (config-files) state."""
    proc = subprocess.run(
        ["dpkg-query", "-W", "-f=${Package}\t${Status}\n", "--", *packages],
        capture_output=True,
        text=True,
        env=_sanitized_env(),
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Unable to verify dpkg rc state (fail-closed): {(proc.stderr or proc.stdout).strip()}"
        )
    states: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "\t" in line:
            p, st = line.split("\t", 1)
            states[p.strip()] = st.strip()
    for pkg in packages:
        st = states.get(pkg, "")
        if "config-files" not in st or "installed" in st.split():
            raise PermissionError(f"Refused to purge non-rc package '{pkg}' (status: {st or 'unknown'})")


def execute_action(action: dict[str, Any], step: int = 0, total: int = 0) -> dict[str, Any]:
    action_type = str(action.get("action_type") or "")
    target = action.get("target_ref") or {}

    if action_type == "probe_snap_cache":
        cache_dir = Path("/var/lib/snapd/cache")
        if cache_dir.is_symlink():
            raise ValueError(f"Refusing to probe symlinked cache directory: {cache_dir}")
        total_bytes, file_count = _dir_stats(cache_dir)
        return {"bytes": total_bytes, "file_count": file_count, "message": f"Scanned {cache_dir}"}

    if action_type == "snap_remove_revision":
        name = str(target.get("snap") or "")
        rev = str(target.get("revision") or "")
        _assert_safe_snap_name(name, allow_protected=True)
        if not SNAP_REV_RE.match(rev):
            raise ValueError(f"Invalid Snap revision: {rev}")
        _assert_snap_revision_is_disabled(name, rev)
        _run_cmd(["snap", "remove", f"--revision={rev}", "--", name], step=step, total=total)
        return {"message": f"Removed {name} rev {rev}"}

    if action_type == "snap_remove_package":
        name = str(target.get("snap") or "")
        purge = bool(target.get("purge", False))
        _assert_safe_snap_name(name, allow_protected=False)
        cmd = ["snap", "remove"]
        if purge:
            cmd.append("--purge")
        cmd.extend(["--", name])
        _run_cmd(cmd, step=step, total=total)
        return {"message": f"Removed Snap {name}"}

    if action_type == "snap_forget_snapshot":
        set_id = str(target.get("set_id") or "")
        if not SNAP_REV_RE.match(set_id):
            raise ValueError(f"Invalid snapshot set ID: {set_id}")
        _run_cmd(["snap", "forget", "--", set_id], step=step, total=total)
        return {"message": f"Forgot snapshot #{set_id}"}

    if action_type == "snap_clean_cache":
        cache_dir = Path("/var/lib/snapd/cache")
        if cache_dir.is_symlink() or not cache_dir.is_dir():
            return {"message": "Snap cache directory not found or invalid", "reclaimed_bytes": 0}
        resolved_cache = cache_dir.resolve()
        reclaimed = 0
        removed = 0
        for entry in resolved_cache.iterdir():
            if entry.is_symlink() or not entry.is_file() or entry.parent != resolved_cache:
                continue
            try:
                st = entry.stat(follow_symlinks=False)
                size = st.st_blocks * 512 if getattr(st, "st_blocks", 0) > 0 else st.st_size
                entry.unlink()
                reclaimed += size
                removed += 1
            except OSError:
                continue
        return {"message": f"Removed {removed} cached file(s) from /var/lib/snapd/cache", "reclaimed_bytes": reclaimed}

    if action_type == "snap_set_retain":
        retain = int(target.get("retain", 2))
        if retain < 2 or retain > 20:
            raise ValueError("refresh.retain must be between 2 and 20")
        _run_cmd(["snap", "set", "system", f"refresh.retain={retain}"], step=step, total=total)
        return {"message": f"Set snap refresh.retain={retain}"}

    if action_type == "snap_refresh":
        names = target.get("names")
        if names and names != "all":
            if not isinstance(names, list):
                raise ValueError("names must be a list or 'all'")
            for n in names:
                _assert_safe_snap_name(str(n), allow_protected=True)
            _run_cmd(["snap", "refresh", "--", *[str(n) for n in names]], step=step, total=total)
            return {"message": f"Refreshed Snaps: {', '.join(str(n) for n in names)}"}
        _run_cmd(["snap", "refresh"], step=step, total=total)
        return {"message": "Refreshed all Snaps"}

    if action_type == "remove_orphan_system_snap_dir":
        name = str(target.get("snap") or "")
        _assert_safe_snap_name(name, allow_protected=False)
        installed = _get_installed_snap_names()
        if name in installed:
            raise PermissionError(f"Snap '{name}' is currently installed; refusing to delete /var/snap/{name}")
        raw_root = Path("/var/snap")
        if raw_root.is_symlink() or not raw_root.is_dir():
            raise ValueError("Invalid /var/snap root directory")
        raw_candidate = raw_root / name
        if raw_candidate.is_symlink():
            raise ValueError(f"Refusing to delete symlink: {raw_candidate}")
        root = raw_root.resolve()
        candidate = raw_candidate.resolve()
        if candidate.parent != root or not candidate.is_dir():
            raise ValueError(f"Invalid orphan system Snap directory: {candidate}")
        reclaimed, _files = _dir_stats(candidate)
        shutil.rmtree(candidate)
        return {"message": f"Removed orphaned /var/snap/{name}", "reclaimed_bytes": reclaimed}

    if action_type == "apt_remove_packages":
        pkgs = [str(p) for p in (target.get("packages") or [])]
        if not pkgs:
            return {"message": "No APT packages specified"}
        _assert_safe_apt_removal(pkgs)
        purge = bool(target.get("purge", True))
        cmd = ["apt-get", "-y", *APT_NONINTERACTIVE_FLAGS, "purge" if purge else "remove", "--", *pkgs]
        _run_cmd(cmd, extra_env={"DEBIAN_FRONTEND": "noninteractive"}, step=step, total=total)
        return {"message": f"Removed {len(pkgs)} APT package(s)"}

    if action_type == "apt_purge_rc":
        pkgs = [str(p) for p in (target.get("packages") or [])]
        if not pkgs:
            return {"message": "No residual config packages specified"}
        _assert_safe_apt_removal(pkgs)
        _assert_apt_packages_are_rc(pkgs)
        _run_cmd(["dpkg", "--purge", "--", *pkgs], extra_env={"DEBIAN_FRONTEND": "noninteractive"}, step=step, total=total)
        return {"message": f"Purged residual configs for {len(pkgs)} package(s)"}

    if action_type == "apt_clean_cache":
        mode = str(target.get("mode") or "clean")
        subcmd = "autoclean" if mode == "autoclean" else "clean"
        _run_cmd(["apt-get", subcmd], extra_env={"DEBIAN_FRONTEND": "noninteractive"}, step=step, total=total)
        return {"message": f"Completed apt-get {subcmd}"}

    if action_type == "apt_update_lists":
        _run_cmd(
            ["apt-get", "-o", "Acquire::Retries=3", "update"],
            extra_env={"DEBIAN_FRONTEND": "noninteractive"},
            step=step,
            total=total,
        )
        return {"message": "Updated APT package lists"}

    if action_type == "apt_upgrade":
        pkgs = target.get("packages")
        if pkgs and pkgs != "all":
            pkg_list = [str(p) for p in pkgs]
            for pkg in pkg_list:
                if not APT_NAME_RE.match(pkg):
                    raise ValueError(f"Invalid APT package name: {pkg}")
            _run_cmd(
                ["apt-get", "-y", *APT_NONINTERACTIVE_FLAGS, "install", "--only-upgrade", "--", *pkg_list],
                extra_env={"DEBIAN_FRONTEND": "noninteractive"},
                step=step,
                total=total,
            )
            return {"message": f"Upgraded {len(pkg_list)} APT package(s)"}
        _run_cmd(
            ["apt-get", "-y", *APT_NONINTERACTIVE_FLAGS, "upgrade"],
            extra_env={"DEBIAN_FRONTEND": "noninteractive"},
            step=step,
            total=total,
        )
        return {"message": "Upgraded all APT packages"}

    if action_type == "flatpak_remove_package":
        ref = str(target.get("ref") or target.get("app_id") or "")
        if ".." in ref or not FLATPAK_REF_RE.match(ref):
            raise ValueError(f"Invalid Flatpak ref: {ref}")
        _run_cmd(["flatpak", "uninstall", "--system", "-y", "--", ref], step=step, total=total)
        return {"message": f"Removed system Flatpak {ref}"}

    if action_type == "flatpak_update":
        refs = target.get("refs")
        if refs and refs != "all":
            ref_list = [str(r) for r in refs]
            for r in ref_list:
                if ".." in r or not FLATPAK_REF_RE.match(r):
                    raise ValueError(f"Invalid Flatpak ref: {r}")
            _run_cmd(["flatpak", "update", "-y", "--", *ref_list], step=step, total=total)
            return {"message": f"Updated {len(ref_list)} Flatpak package(s)"}
        _run_cmd(["flatpak", "update", "-y"], step=step, total=total)
        return {"message": "Updated all Flatpak packages"}

    raise ValueError(f"Unsupported action_type: {action_type}")


def parse_and_validate_payload(raw: str) -> list[dict[str, Any]]:
    """Parse stdin JSON with strict size and batch-length limits."""
    if len(raw.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise ValueError(f"Payload exceeds maximum allowed size ({MAX_PAYLOAD_BYTES} bytes)")
    payload = json.loads(raw)
    actions = payload.get("actions")
    if not isinstance(actions, list):
        raise ValueError("Payload must contain an 'actions' list")
    if len(actions) > MAX_ACTIONS_PER_BATCH:
        raise ValueError(f"Too many actions in a single batch (max {MAX_ACTIONS_PER_BATCH})")
    return actions


def main() -> int:
    try:
        raw = sys.stdin.read(MAX_PAYLOAD_BYTES + 1)
        actions = parse_and_validate_payload(raw)
    except Exception as exc:
        emit({"event": "error", "message": f"Invalid helper payload: {exc}", "success": False})
        return 2

    total = len(actions)
    failures = 0

    for idx, action in enumerate(actions, start=1):
        desc = str(action.get("description") or action.get("action_type") or f"Action {idx}")
        emit({"event": "progress", "step": idx, "total": total, "message": desc})
        try:
            res = execute_action(action, step=idx, total=total)
            emit(
                {
                    "event": "item_done",
                    "step": idx,
                    "total": total,
                    "message": res.get("message", desc),
                    "reclaimed_bytes": int(res.get("reclaimed_bytes", action.get("estimated_bytes", 0)) or 0),
                    "data": res,
                    "success": True,
                }
            )
        except Exception as exc:
            failures += 1
            emit(
                {
                    "event": "error",
                    "step": idx,
                    "total": total,
                    "message": str(exc),
                    "success": False,
                }
            )

    emit({"event": "finished", "step": total, "total": total, "success": failures == 0})
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
