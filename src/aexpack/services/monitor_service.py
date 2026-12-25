"""Optional systemd --user timer management and GNOME desktop notification checker."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from aexpack.i18n import _
from aexpack.services.audit_service import AuditService
from aexpack.services.settings_service import AEXPackSettings, SettingsService
from aexpack.utils.formatting import format_bytes

SERVICE_NAME = "aexpack-monitor.service"
TIMER_NAME = "aexpack-monitor.timer"


def default_systemd_user_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "systemd" / "user"


def resolve_gpm_exec_command() -> str:
    """Resolve the ExecStart command for systemd --user unit."""
    if os.environ.get("AEXPACK_DEV_MODE") == "1":
        repo_root = os.environ.get("AEXPACK_REPO_ROOT")
        if repo_root:
            dev_script = Path(repo_root) / "scripts" / "run-dev.sh"
            if dev_script.is_file():
                return f"{dev_script} --check-threshold --notify"
    installed = shutil.which("aexpack")
    if installed:
        return f"{installed} --check-threshold --notify"
    return "/usr/bin/aexpack --check-threshold --notify"


def render_systemd_units(interval_hours: int, exec_cmd: Optional[str] = None) -> tuple[str, str]:
    """Generate (service_text, timer_text) for user-space systemd monitoring."""
    hours = max(1, min(168, int(interval_hours)))
    cmd = exec_cmd or resolve_gpm_exec_command()
    service_unit = (
        "[Unit]\n"
        "Description=AEXPack Reclaimable Storage Threshold Check\n"
        "After=graphical-session.target\n\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart={cmd}\n"
    )
    timer_unit = (
        "[Unit]\n"
        "Description=Periodic AEXPack Reclaimable Storage Check\n\n"
        "[Timer]\n"
        "OnStartupSec=10min\n"
        f"OnUnitActiveSec={hours}h\n"
        "Persistent=true\n\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    return service_unit, timer_unit


@dataclass(slots=True)
class ThresholdCheckResult:
    reclaimable_bytes: int
    threshold_bytes: int
    exceeded: bool
    notified: bool
    summary: str


def send_desktop_notification(title: str, body: str, icon: str = "io.github.ardinal03.AEXPack") -> bool:
    """Send a GNOME desktop notification via D-Bus org.freedesktop.Notifications or notify-send."""
    try:
        import dbus

        bus = dbus.SessionBus()
        obj = bus.get_object("org.freedesktop.Notifications", "/org/freedesktop/Notifications")
        iface = dbus.Interface(obj, "org.freedesktop.Notifications")
        iface.Notify("AEXPack", 0, icon, title, body, [], {"urgency": dbus.Byte(1)}, 8000)
        return True
    except Exception:
        pass

    if shutil.which("notify-send"):
        proc = subprocess.run(
            ["notify-send", "-a", "AEXPack", "-i", icon, title, body],
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0
    return False


class MonitorService:
    """Manages optional systemd --user periodic checks and threshold notifications."""

    def __init__(
        self,
        systemd_user_dir: Optional[Path] = None,
        settings_service: Optional[SettingsService] = None,
        audit_service: Optional[AuditService] = None,
    ) -> None:
        self.systemd_user_dir = systemd_user_dir or default_systemd_user_dir()
        self.settings_service = settings_service or SettingsService()
        self.audit_service = audit_service or AuditService()

    def is_timer_enabled(self) -> bool:
        if not shutil.which("systemctl"):
            return (self.systemd_user_dir / TIMER_NAME).is_file()
        proc = subprocess.run(
            ["systemctl", "--user", "is-enabled", TIMER_NAME],
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0 and proc.stdout.strip() == "enabled"

    def apply_settings(self, settings: AEXPackSettings) -> tuple[bool, str]:
        """Save settings and sync systemd --user timer state."""
        self.settings_service.save(settings)
        if settings.notify_enabled:
            return self.enable_timer(settings.notify_interval_hours)
        return self.disable_timer()

    def enable_timer(self, interval_hours: int = 24) -> tuple[bool, str]:
        self.systemd_user_dir.mkdir(parents=True, exist_ok=True)
        svc_text, tmr_text = render_systemd_units(interval_hours)
        (self.systemd_user_dir / SERVICE_NAME).write_text(svc_text, encoding="utf-8")
        (self.systemd_user_dir / TIMER_NAME).write_text(tmr_text, encoding="utf-8")

        if not shutil.which("systemctl"):
            return True, _("Wrote systemd user unit files (systemctl not found).")

        subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, check=False)
        proc = subprocess.run(
            ["systemctl", "--user", "enable", "--now", TIMER_NAME],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return False, (proc.stderr or proc.stdout or _("Failed to enable systemd user timer.")).strip()
        return True, _("Background storage monitor enabled (every {h}h).").format(h=interval_hours)

    def disable_timer(self) -> tuple[bool, str]:
        if shutil.which("systemctl"):
            subprocess.run(
                ["systemctl", "--user", "disable", "--now", TIMER_NAME],
                capture_output=True,
                check=False,
            )
        for fname in (TIMER_NAME, SERVICE_NAME):
            path = self.systemd_user_dir / fname
            if path.exists():
                try:
                    path.unlink()
                except OSError:
                    pass
        if shutil.which("systemctl"):
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, check=False)
        return True, _("Background storage monitor disabled.")

    def check_threshold(
        self,
        threshold_mb: Optional[int] = None,
        notify: bool = False,
    ) -> ThresholdCheckResult:
        settings = self.settings_service.load()
        limit_mb = threshold_mb if threshold_mb is not None else settings.notify_threshold_mb
        threshold_bytes = int(limit_mb) * 1_000_000

        report = self.audit_service.run_audit()
        reclaimable = report.total_reclaimable_bytes
        exceeded = reclaimable >= threshold_bytes

        title = _("AEXPack: {size} Reclaimable Storage Detected").format(size=format_bytes(reclaimable))
        body = _(
            "Reclaimable Snap/APT/Flatpak storage ({size}) exceeded your {limit} MB threshold. "
            "Open AEXPack to review and clean safely."
        ).format(size=format_bytes(reclaimable), limit=limit_mb)

        notified = False
        if exceeded and notify:
            notified = send_desktop_notification(title, body)

        return ThresholdCheckResult(
            reclaimable_bytes=reclaimable,
            threshold_bytes=threshold_bytes,
            exceeded=exceeded,
            notified=notified,
            summary=body if exceeded else _("Below threshold ({size} / {limit} MB).").format(
                size=format_bytes(reclaimable), limit=limit_mb
            ),
        )
