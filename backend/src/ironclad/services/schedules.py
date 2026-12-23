"""Schedule reconciliation across systemd and the database."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import BackupJob, ScheduleState
from ironclad.scheduling.manual import ManualScheduler
from ironclad.scheduling.systemd import (
    SystemdScheduler,
    detect_missed_run,
    render_units,
    unit_names,
)
from ironclad.services import audit


class ScheduleService:
    def __init__(self, factory: sessionmaker[Session], settings: Settings) -> None:
        self.factory = factory
        self.settings = settings

    def scheduler(self, *, mode: str = "user") -> SystemdScheduler | ManualScheduler:
        if mode not in {"user", "system"}:
            raise ValueError("mode must be user or system")
        return SystemdScheduler(self.settings, user_mode=mode == "user")

    def list_all(self) -> list[dict[str, Any]]:
        session = self.factory()
        try:
            jobs = list(session.scalars(select(BackupJob).order_by(BackupJob.name)).all())
            out = []
            for job in jobs:
                state = session.get(ScheduleState, job.id)
                if state is None:
                    state = ScheduleState(job_id=job.id, sync_status="NOT_INSTALLED", scheduler_backend="manual")
                    session.add(state)
                    session.flush()
                out.append(self._serialize(job, state))
            session.commit()
            return out
        finally:
            session.close()

    def preview_units(self, job_id: str, *, mode: str = "user") -> dict[str, Any]:
        fixture = self._fixture(job_id)
        bin_path = self._ironclad_bin()
        units = render_units(
            job_id=fixture.id,
            job_name=fixture.name,
            schedule_kind=fixture.schedule_kind,
            schedule_expr=fixture.schedule_expr,
            ironclad_bin=bin_path,
            config_dir=self.settings.config_dir,
            system_mode=mode == "system",
        )
        return {
            "job_id": fixture.id,
            "service": units.service_name,
            "timer": units.timer_name,
            "service_content": units.service_content,
            "timer_content": units.timer_content,
            "managed_marker": "# Managed-By: IRONCLAD",
        }

    def install(self, job_id: str, *, mode: str = "user", actor: str = "api_token") -> dict[str, Any]:
        job = self._fixture(job_id)
        scheduler = self.scheduler(mode=mode)
        session = self.factory()
        try:
            state = session.get(ScheduleState, job_id)
            if state is None:
                state = ScheduleState(job_id=job_id)
                session.add(state)
                session.flush()
            if job.schedule_kind == "manual" or not job.schedule_enabled:
                state.scheduler_backend = "manual"
                state.sync_status = "UNSUPPORTED"
                state.installed = False
                state.next_run_at = None
                state.error_message = "Job has a manual schedule; no unit was installed."
            elif not isinstance(scheduler, SystemdScheduler):
                state = ManualScheduler().install(state)
            else:
                units = render_units(
                    job_id=job.id,
                    job_name=job.name,
                    schedule_kind=job.schedule_kind,
                    schedule_expr=job.schedule_expr,
                    ironclad_bin=self._ironclad_bin(),
                    config_dir=self.settings.config_dir,
                    system_mode=mode == "system",
                )
                state = scheduler.install(state, units)
                if state.sync_status == "SYNCED":
                    state.enabled = True
                job.schedule_enabled = state.sync_status == "SYNCED"
            session.commit()
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="schedule.install",
                resource_type="job",
                resource_id=job_id,
                outcome="SUCCESS" if state.sync_status == "SYNCED" else "FAILURE",
                metadata={"mode": mode, "sync_status": state.sync_status},
            )
            session.commit()
            return self._serialize(job, state)
        finally:
            session.close()

    def sync(self, job_id: str, *, mode: str = "user", actor: str = "api_token") -> dict[str, Any]:
        job = self._fixture(job_id)
        scheduler = self.scheduler(mode=mode)
        session = self.factory()
        try:
            state = session.get(ScheduleState, job_id)
            if state is None:
                state = ScheduleState(job_id=job_id)
                session.add(state)
                session.flush()
            if not isinstance(scheduler, SystemdScheduler):
                state = ManualScheduler().install(state)
            else:
                state = scheduler.refresh(state)
                state.missed_run = detect_missed_run(
                    state, kind=job.schedule_kind, expr=job.schedule_expr
                )
                last_run = job.last_full_success_at
                if last_run is not None:
                    state.last_triggered_at = last_run
            session.commit()
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="schedule.sync",
                resource_type="job",
                resource_id=job_id,
                metadata={"sync_status": state.sync_status, "missed_run": state.missed_run},
            )
            session.commit()
            return self._serialize(job, state)
        finally:
            session.close()

    def remove(self, job_id: str, *, mode: str = "user", actor: str = "api_token") -> dict[str, Any]:
        job = self._fixture(job_id)
        scheduler = self.scheduler(mode=mode)
        session = self.factory()
        try:
            state = session.get(ScheduleState, job_id)
            if state is None:
                state = ScheduleState(job_id=job_id)
                session.add(state)
                session.flush()
            if isinstance(scheduler, SystemdScheduler):
                state = scheduler.remove(state)
            else:
                state = ManualScheduler().remove(state)
            job.schedule_enabled = False
            session.commit()
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="schedule.remove",
                resource_type="job",
                resource_id=job_id,
                metadata={"mode": mode},
            )
            session.commit()
            return self._serialize(job, state)
        finally:
            session.close()

    # -- helpers --------------------------------------------------------
    def _fixture(self, job_id: str) -> BackupJob:
        session = self.factory()
        try:
            job = session.get(BackupJob, job_id)
            if job is None:
                raise LookupError(f"job {job_id} not found")
            return job
        finally:
            session.close()

    def _ironclad_bin(self) -> str:
        import shutil
        import sys
        from pathlib import Path

        local = Path.home() / ".local" / "bin" / "ironclad"
        if local.exists():
            return str(local)
        found = shutil.which("ironclad")
        if found:
            return found
        sibling = Path(sys.executable).parent / "ironclad"
        return str(sibling) if sibling.exists() else "ironclad"

    @staticmethod
    def _serialize(job: BackupJob, state: ScheduleState) -> dict[str, Any]:
        service_name, timer_name = unit_names(job.id, job.name)
        return {
            "job_id": job.id,
            "job_name": job.name,
            "schedule_kind": job.schedule_kind,
            "schedule_expr": job.schedule_expr,
            "schedule_enabled": job.schedule_enabled,
            "backend": state.scheduler_backend,
            "unit_name": state.unit_name or timer_name,
            "service_name": service_name,
            "installed": state.installed,
            "active": state.active,
            "enabled": state.enabled,
            "next_run_at": state.next_run_at.isoformat() if state.next_run_at else None,
            "last_triggered_at": state.last_triggered_at.isoformat() if state.last_triggered_at else None,
            "expected_prev_run_at": state.expected_prev_run_at.isoformat()
            if state.expected_prev_run_at
            else None,
            "missed_run": state.missed_run,
            "sync_status": state.sync_status,
            "last_synced_at": state.last_synced_at.isoformat() if state.last_synced_at else None,
            "error_message": state.error_message,
        }
