"""Honest manual-only scheduling fallback."""

from __future__ import annotations

from ironclad.db.models import ScheduleState, utcnow


class ManualScheduler:
    backend_name = "manual"
    supported = False

    def describe(self) -> dict[str, object]:
        return {
            "backend": "manual",
            "supported": False,
            "detail": "systemd is unavailable; no automatic runs will happen.",
        }

    def install(self, state: ScheduleState, _units: object = None) -> ScheduleState:
        state.scheduler_backend = "manual"
        state.sync_status = "UNSUPPORTED"
        state.installed = False
        state.active = False
        state.enabled = False
        state.unit_name = None
        state.next_run_at = None
        state.last_synced_at = utcnow()
        state.error_message = (
            "MANUAL_ONLY: systemd is not available, so this schedule cannot run automatically. "
            "Run `ironclad jobs run <id>` manually or from another scheduler."
        )
        return state

    def remove(self, state: ScheduleState) -> ScheduleState:
        state.installed = False
        state.sync_status = "NOT_INSTALLED"
        state.unit_name = None
        state.last_synced_at = utcnow()
        return state
