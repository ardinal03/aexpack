"""Client for executing DryRunPlans and privileged probes via pkexec aexpack-helper."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

from aexpack.i18n import _
from aexpack.models import DryRunPlan, ExecutionEvent, ExecutionSummary, PlannedAction
from aexpack.services.trash_service import trash_or_delete_user_data_dir, trash_or_delete_user_snap_dir

INSTALLED_HELPER_PATH = Path("/usr/libexec/aexpack-helper")


def _verify_helper_integrity(helper_path: Path, require_root_owner: bool) -> None:
    """Verify helper binary is a regular file with safe ownership and permissions."""
    if helper_path.is_symlink() or not helper_path.is_file():
        raise PermissionError(f"Refusing to execute non-regular helper: {helper_path}")
    st = helper_path.stat(follow_symlinks=False)
    if require_root_owner:
        if st.st_uid != 0:
            raise PermissionError(f"Installed helper {helper_path} is not owned by root")
        if st.st_mode & 0o022:
            raise PermissionError(f"Installed helper {helper_path} is group/world-writable")
    else:
        if st.st_uid not in (0, os.getuid()):
            raise PermissionError(f"Dev helper {helper_path} has untrusted owner")
        if st.st_mode & 0o002:
            raise PermissionError(f"Dev helper {helper_path} is world-writable")


def resolve_helper_command() -> list[str]:
    """Locate and verify aexpack-helper executable for pkexec.

    When running from a system installation under /usr/, AEXPACK_DEV_MODE is ignored
    and only the root-owned /usr/libexec/aexpack-helper is permitted.
    """
    running_installed = str(Path(__file__).resolve()).startswith("/usr/")
    if not running_installed and os.environ.get("AEXPACK_DEV_MODE") == "1":
        repo_root = os.environ.get("AEXPACK_REPO_ROOT")
        if repo_root:
            dev_helper = Path(repo_root) / "src" / "aexpack" / "helper" / "aexpack_helper.py"
            if dev_helper.exists():
                _verify_helper_integrity(dev_helper, require_root_owner=False)
                return ["/usr/bin/python3", str(dev_helper)]
    if INSTALLED_HELPER_PATH.exists():
        _verify_helper_integrity(INSTALLED_HELPER_PATH, require_root_owner=True)
        return [str(INSTALLED_HELPER_PATH)]
    raise FileNotFoundError(
        _("Privileged helper not found at /usr/libexec/aexpack-helper (or AEXPACK_DEV_MODE=1).")
    )


class PrivilegedClient:
    """Runs user-space actions and batches privileged actions into a single pkexec call."""

    def execute_plan(
        self,
        plan: DryRunPlan,
        on_event: Optional[Callable[[ExecutionEvent], None]] = None,
    ) -> ExecutionSummary:
        summary = ExecutionSummary()
        total_steps = plan.total_actions
        step = 0

        def emit_ev(ev: ExecutionEvent) -> None:
            if on_event:
                on_event(ev)

        # 1. Execute user-space actions (~/snap, ~/.var/app Trash/delete, user Flatpak) without root
        for action in plan.user_actions:
            step += 1
            emit_ev(ExecutionEvent(event="progress", step=step, total=total_steps, message=action.description))
            try:
                if action.action_type in ("trash_orphan_user_flatpak_dir", "delete_orphan_user_flatpak_dir"):
                    msg = trash_or_delete_user_data_dir(
                        action.target_ref["path"],
                        allowed_root=Path.home() / ".var" / "app",
                        use_trash=action.use_trash,
                    )
                elif action.action_type == "flatpak_remove_package":
                    target_ref = str(action.target_ref.get("ref") or action.target_ref.get("app_id") or "")
                    proc = subprocess.run(
                        ["flatpak", "uninstall", "--user", "-y", target_ref],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if proc.returncode != 0:
                        raise RuntimeError((proc.stderr or proc.stdout).strip() or "Flatpak uninstall failed")
                    msg = f"Removed user Flatpak {target_ref}"
                else:
                    msg = trash_or_delete_user_snap_dir(
                        action.target_ref["path"],
                        use_trash=action.use_trash,
                    )
                summary.succeeded += 1
                summary.reclaimed_bytes += action.estimated_bytes
                summary.logs.append(msg)
                emit_ev(
                    ExecutionEvent(
                        event="item_done",
                        step=step,
                        total=total_steps,
                        message=msg,
                        reclaimed_bytes=action.estimated_bytes,
                        success=True,
                    )
                )
            except Exception as exc:
                summary.failed += 1
                summary.errors.append(str(exc))
                summary.logs.append(f"ERROR: {exc}")
                emit_ev(
                    ExecutionEvent(
                        event="error",
                        step=step,
                        total=total_steps,
                        message=str(exc),
                        success=False,
                    )
                )

        # 2. Execute all privileged actions in a single pkexec batch
        if plan.privileged_actions:
            self._run_helper_batch(
                actions=plan.privileged_actions,
                step_offset=step,
                total_steps=total_steps,
                summary=summary,
                on_event=on_event,
            )

        emit_ev(
            ExecutionEvent(
                event="finished",
                step=total_steps,
                total=total_steps,
                message=_("Completed"),
                reclaimed_bytes=summary.reclaimed_bytes,
                success=summary.failed == 0,
            )
        )
        return summary

    def probe_snap_cache(self) -> tuple[int, int]:
        """Invoke privileged helper once to measure /var/lib/snapd/cache."""
        action = PlannedAction(
            action_type="probe_snap_cache",
            description=_("Measure /var/lib/snapd/cache"),
            target_ref={},
            estimated_bytes=0,
            requires_root=True,
        )
        result_data: dict[str, Any] = {}
        summary = ExecutionSummary()

        self._run_helper_batch(
            actions=[action],
            step_offset=0,
            total_steps=1,
            summary=summary,
            raw_data_sink=result_data,
        )
        if summary.errors:
            raise RuntimeError(summary.errors[0])
        return int(result_data.get("bytes", 0)), int(result_data.get("file_count", 0))

    def run_single_privileged_action(
        self,
        action: PlannedAction,
        on_event: Optional[Callable[[ExecutionEvent], None]] = None,
    ) -> ExecutionSummary:
        plan = DryRunPlan(privileged_actions=[action])
        return self.execute_plan(plan, on_event=on_event)

    def _run_helper_batch(
        self,
        actions: list[PlannedAction],
        step_offset: int,
        total_steps: int,
        summary: ExecutionSummary,
        on_event: Optional[Callable[[ExecutionEvent], None]] = None,
        raw_data_sink: Optional[dict[str, Any]] = None,
    ) -> None:
        payload = {
            "actions": [
                {
                    "action_type": a.action_type,
                    "description": a.description,
                    "target_ref": a.target_ref,
                    "estimated_bytes": a.estimated_bytes,
                }
                for a in actions
            ]
        }

        try:
            cmd = ["pkexec", *resolve_helper_command()]
        except (PermissionError, FileNotFoundError) as exc:
            summary.failed += len(actions)
            summary.errors.append(str(exc))
            summary.logs.append(f"ERROR: {exc}")
            return

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except FileNotFoundError:
            err = _("pkexec is not installed; cannot perform privileged operations.")
            summary.failed += len(actions)
            summary.errors.append(err)
            return

        assert proc.stdin is not None
        assert proc.stdout is not None
        assert proc.stderr is not None

        try:
            proc.stdin.write(json.dumps(payload))
            proc.stdin.close()
        except BrokenPipeError:
            pass

        got_events = False
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev_raw = json.loads(line)
            except json.JSONDecodeError:
                summary.logs.append(line)
                continue

            got_events = True
            ev_type = str(ev_raw.get("event") or "")
            local_step = int(ev_raw.get("step") or 0)
            msg = str(ev_raw.get("message") or "")
            reclaimed = int(ev_raw.get("reclaimed_bytes") or 0)

            if ev_type == "item_done":
                summary.succeeded += 1
                summary.reclaimed_bytes += reclaimed
                summary.logs.append(msg)
                if raw_data_sink is not None and isinstance(ev_raw.get("data"), dict):
                    raw_data_sink.update(ev_raw["data"])
            elif ev_type == "error":
                summary.failed += 1
                summary.errors.append(msg)
                summary.logs.append(f"ERROR: {msg}")

            if on_event and ev_type in ("progress", "log", "item_done", "error"):
                on_event(
                    ExecutionEvent(
                        event=ev_type,
                        step=step_offset + local_step,
                        total=total_steps,
                        message=msg,
                        reclaimed_bytes=reclaimed,
                        success=bool(ev_raw.get("success", True)),
                    )
                )

        stderr_text = proc.stderr.read().strip()
        returncode = proc.wait()

        if returncode in (126, 127) and not got_events:
            msg = _("Authentication cancelled by user.")
            summary.failed += len(actions)
            summary.errors.append(msg)
            summary.logs.append(msg)
        elif returncode != 0 and not got_events:
            msg = stderr_text or _("Privileged helper exited with code {code}.").format(code=returncode)
            summary.failed += len(actions)
            summary.errors.append(msg)
            summary.logs.append(msg)
