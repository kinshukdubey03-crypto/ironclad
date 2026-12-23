"""Schedule expression validation and honest next/previous tick calculation."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta

from ironclad.security.subprocess_runner import run

ALLOWED_KINDS = {"hourly", "daily", "weekly", "custom", "manual"}

# Deliberately narrow grammar: no shell metacharacters can enter a unit file.
ON_CALENDAR_RE = re.compile(
    r"^[A-Za-z0-9*:,.+\-/ ]{1,100}$"
)


class ScheduleError(ValueError):
    pass


def validate_schedule(kind: str, expr: str | None, *, check_systemd: bool = False) -> str | None:
    if kind not in ALLOWED_KINDS:
        raise ScheduleError(f"unknown schedule kind: {kind}")
    if kind == "manual":
        return None
    if kind in {"hourly", "daily", "weekly"}:
        if expr and expr not in {kind}:
            raise ScheduleError(f"schedule expression for {kind} must be empty or {kind!r}")
        return kind
    if not expr:
        raise ScheduleError("custom schedules require an OnCalendar expression")
    if not ON_CALENDAR_RE.fullmatch(expr):
        raise ScheduleError(
            "OnCalendar expression contains unsupported characters; "
            "use e.g. '*-*-* 02:30:00' or 'Mon..Fri *-*-* 06:00:00'"
        )
    if check_systemd:
        reason = systemd_calendar_error(expr)
        if reason:
            raise ScheduleError(reason)
    return expr


def expr_for(kind: str, expr: str | None) -> str:
    if kind == "manual":
        return ""
    return expr or kind


def systemd_calendar_error(expr: str) -> str | None:
    if not shutil.which("systemd-analyze"):
        return None
    result = run(["systemd-analyze", "calendar", expr], timeout=20)
    if result.returncode != 0:
        message = result.stderr_tail.strip().splitlines()
        return "systemd rejected the schedule" + (f": {message[0]}" if message else "")
    return None


def systemd_next_elapse(expr: str) -> datetime | None:
    if not shutil.which("systemd-analyze"):
        return None
    result = run(["systemd-analyze", "calendar", expr], timeout=20)
    if result.returncode != 0:
        return None
    for line in result.stdout_lines:
        if "Next elapse:" in line:
            raw = line.split("Next elapse:", 1)[1].strip()
            # Example: "Wed 2026-12-23 02:00:00 UTC (in 3h)"
            match = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})", raw)
            if match:
                try:
                    return datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    return None
    return None


def next_run(kind: str, expr: str | None, after: datetime) -> datetime | None:
    if kind == "manual":
        return None
    if kind == "hourly":
        return after.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    if kind == "daily":
        candidate = after.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        return candidate
    if kind == "weekly":
        start = after.replace(hour=0, minute=0, second=0, microsecond=0)
        return start + timedelta(days=(7 - start.weekday()) % 7 or 7)
    resolved = systemd_next_elapse(expr or "")
    return resolved


def previous_run(kind: str, expr: str | None, before: datetime) -> datetime | None:
    if kind == "manual":
        return None
    if kind == "hourly":
        return before.replace(minute=0, second=0, microsecond=0)
    if kind == "daily":
        start = before.replace(hour=0, minute=0, second=0, microsecond=0)
        return start - timedelta(days=1) if before == start else start
    if kind == "weekly":
        start = before.replace(hour=0, minute=0, second=0, microsecond=0)
        return start - timedelta(days=7)
    nxt = systemd_next_elapse(expr or "")
    if nxt is None:
        return None
    return nxt - timedelta(days=1)


@dataclass(frozen=True)
class SchedulePreview:
    kind: str
    expression: str
    next_run_at: datetime | None
    valid: bool
    detail: str = ""
