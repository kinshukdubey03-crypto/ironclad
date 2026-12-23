"""systemd user/system unit generation and live state reconciliation."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from ironclad.config import Settings
from ironclad.db.models import ScheduleState, utcnow
from ironclad.scheduling.calendar import expr_for, previous_run, validate_schedule
from ironclad.security.paths import sanitize_slug
from ironclad.security.subprocess_runner import run

MANAGED_MARKER = "# Managed-By: IRONCLAD"


class SchedulerError(RuntimeError):
    pass


@dataclass
class UnitFiles:
    service_name: str
    timer_name: str
    service_content: str
    timer_content: str


def unit_names(job_id: str, job_name: str) -> tuple[str, str]:
    slug = sanitize_slug(job_name)
    short = "".join(ch for ch in job_id if ch.isalnum())[:8].lower()
    base = f"ironclad-job-{slug}-{short}"
    return f"{base}.service", f"{base}.timer"


def render_units(
    *,
    job_id: str,
    job_name: str,
    schedule_kind: str,
    schedule_expr: str | None,
    ironclad_bin: str,
    config_dir: Path,
    system_mode: bool = False,
) -> UnitFiles:
    validate_schedule(schedule_kind, schedule_expr, check_systemd=True)
    service_name, timer_name = unit_names(job_id, job_name)
    on_calendar = expr_for(schedule_kind, schedule_expr)
    ran = "scheduled"
    service = f"""[Unit]
{MANAGED_MARKER} ({job_id})
Description=IRONCLAD backup job: {job_name}
After=network-online.target

[Service]
Type=oneshot
ExecStart={ironclad_bin} --config-dir {config_dir} jobs run {job_id} --trigger {ran} --quiet
NoNewPrivileges=true
PrivateTmp=true
UMask=0077
TimeoutStartSec=6h
"""
    timer = f"""[Unit]
{MANAGED_MARKER} ({job_id})
Description=IRONCLAD timer for: {job_name}

[Timer]
OnCalendar={on_calendar}
Persistent=true
RandomizedDelaySec=5m
AccuracySec=1m
Unit={service_name}

[Install]
WantedBy=timers.target
"""
    return UnitFiles(service_name, timer_name, service, timer)


def systemd_available(user_mode: bool = True) -> bool:
    if not shutil.which("systemctl"):
        return False
    args = ["systemctl", "--user", "is-system-running"] if user_mode else ["systemctl", "is-system-running"]
    result = run(args, timeout=20)
    return result.returncode in {0, 1} and not _no_bus(result.stderr_tail)


def _no_bus(stderr: str) -> bool:
    lowered = stderr.lower()
    return any(
        marker in lowered
        for marker in (
            "failed to connect to bus",
            "system has not been booted",
            "no medium found",
            "transport endpoint is not connected",
        )
    )


def unit_dir(user_mode: bool = True) -> Path:
    if user_mode:
        return Path.home() / ".config" / "systemd" / "user"
    return Path("/etc/systemd/system")


class SystemdScheduler:
    def __init__(self, settings: Settings, *, user_mode: bool = True) -> None:
        self.settings = settings
        self.user_mode = user_mode

    @property
    def backend_name(self) -> str:
        return "systemd_user" if self.user_mode else "systemd_system"

    def systemctl(self, *args: str) -> tuple[int, str]:
        base = ["systemctl"]
        if self.user_mode:
            base.append("--user")
        result = run([*base, *args], timeout=30)
        code = result.returncode if result.returncode is not None else -1
        return code, (result.stdout_tail or result.stderr_tail)

    def install(self, state: ScheduleState, units: UnitFiles) -> ScheduleState:
        if not systemd_available(self.user_mode):
            state.scheduler_backend = "manual"
            state.sync_status = "UNSUPPORTED"
            state.installed = False
            state.error_message = "systemd is unavailable; schedules run in MANUAL_ONLY mode"
            return state
        directory = unit_dir(self.user_mode)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / units.service_name).write_text(units.service_content, encoding="utf-8")
        (directory / units.timer_name).write_text(units.timer_content, encoding="utf-8")
        if shutil.which("systemd-analyze"):
            verify_args = [
                "systemd-analyze",
                "verify",
                str(directory / units.service_name),
                str(directory / units.timer_name),
            ]
            if self.user_mode:
                verify_args.insert(1, "--user")
            verify = run(verify_args, timeout=30)
            if verify.returncode != 0:
                state.sync_status = "ERROR"
                state.error_message = verify.stderr_tail[:1000]
                state.installed = True
                return state
        code, out = self.systemctl("daemon-reload")
        if code != 0:
            state.sync_status = "ERROR"
            state.error_message = out[:1000]
            return state
        code, out = self.systemctl("enable", "--now", units.timer_name)
        state.installed = True
        state.enabled = code == 0
        state.active = code == 0
        state.scheduler_backend = self.backend_name
        state.unit_name = units.timer_name
        state.sync_status = "SYNCED" if code == 0 else "ERROR"
        state.error_message = None if code == 0 else out[:1000]
        state.last_synced_at = utcnow()
        self.refresh(state)
        return state

    def refresh(self, state: ScheduleState) -> ScheduleState:
        if not state.unit_name or not systemd_available(self.user_mode):
            state.sync_status = "UNSUPPORTED" if not systemd_available(self.user_mode) else state.sync_status
            return state
        code, out = self.systemctl(
            "show",
            state.unit_name,
            "--property=ActiveState,NextElapseUSecRealtime,LastTriggerUSec,LoadState",
        )
        if code != 0:
            state.sync_status = "ERROR"
            state.error_message = out[:1000]
            return state
        props = dict(
            line.split("=", 1) for line in out.splitlines() if "=" in line
        )
        state.active = props.get("ActiveState") == "active"
        state.enabled = state.enabled
        load = props.get("LoadState", "")
        if load in {"not-found", ""}:
            state.sync_status = "NOT_INSTALLED"
            state.installed = False
            state.error_message = "unit is not loaded; run sync to reinstall"
            return state
        next_elapse = _parse_usec(props.get("NextElapseUSecRealtime", ""))
        state.next_run_at = next_elapse
        state.installed = True
        state.sync_status = "SYNCED"
        state.error_message = None
        state.last_synced_at = utcnow()
        return state

    def remove(self, state: ScheduleState) -> ScheduleState:
        if state.unit_name and systemd_available(self.user_mode):
            self.systemctl("disable", "--now", state.unit_name)
        if state.unit_name:
            for suffix in (".timer", ".service"):
                name = state.unit_name[: -len(".timer")] if state.unit_name.endswith(".timer") else state.unit_name
                path = unit_dir(self.user_mode) / f"{name}{suffix}"
                if path.exists():
                    if MANAGED_MARKER not in path.read_text(encoding="utf-8", errors="ignore"):
                        continue
                    path.unlink()
            self.systemctl("daemon-reload")
        state.installed = False
        state.active = False
        state.enabled = False
        state.unit_name = None
        state.sync_status = "NOT_INSTALLED"
        state.next_run_at = None
        state.last_synced_at = utcnow()
        return state


def detect_missed_run(state: ScheduleState, *, kind: str, expr: str | None, now: datetime | None = None) -> bool:
    if not state.installed or state.scheduler_backend == "manual":
        return False
    expected = previous_run(kind, expr, now or utcnow())
    state.expected_prev_run_at = expected
    if expected is None:
        return False
    last = state.last_triggered_at
    return last is None or last < expected - timedelta(minutes=1)


def _parse_usec(value: str) -> datetime | None:
    if not value or value in {"n/a", "0"}:
        return None
    try:
        micros = int(value)
    except ValueError:
        return None
    if micros <= 0:
        return None
    from datetime import UTC

    return datetime.fromtimestamp(micros / 1_000_000, tz=UTC).replace(tzinfo=None)
