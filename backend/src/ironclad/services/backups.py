"""Backup execution: locks, tagging, progress, cancellation and run records."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import BackupJob, JobRun, Repository, utcnow
from ironclad.engines.base import EngineError, Outcome
from ironclad.locking.locks import FileLock, LockBusy, LockManager
from ironclad.security.subprocess_runner import cancel_process_group
from ironclad.services import audit
from ironclad.services.repositories import RepositoryService
from ironclad.services.runlog import RunLog

ACTIVE_STATUSES = {"QUEUED", "RUNNING"}
TERMINAL_STATUSES = {
    "SUCCEEDED",
    "PARTIAL_SUCCESS",
    "FAILED",
    "CANCELLED",
    "TIMED_OUT",
    "INTERRUPTED",
}

STATUS_FOR_OUTCOME = {
    Outcome.SUCCEEDED: "SUCCEEDED",
    Outcome.PARTIAL_SUCCESS: "PARTIAL_SUCCESS",
    Outcome.REPOSITORY_NOT_FOUND: "FAILED",
    Outcome.REPOSITORY_LOCKED: "FAILED",
    Outcome.INVALID_CREDENTIALS: "FAILED",
    Outcome.FAILED: "FAILED",
    Outcome.TIMED_OUT: "TIMED_OUT",
}


class BackupService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        settings: Settings,
        locks: LockManager,
        repositories: RepositoryService,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.locks = locks
        self.repositories = repositories
        self.runlog = RunLog(settings.log_dir)
        self._threads: dict[str, threading.Thread] = {}

    # -- creation -------------------------------------------------------
    def _create_run(self, job: BackupJob, trigger: str) -> JobRun:
        session = self.factory()
        try:
            active = session.scalars(
                select(JobRun).where(
                    JobRun.job_id == job.id, JobRun.status.in_(ACTIVE_STATUSES)
                )
            ).first()
            if active is not None:
                raise LockBusy(f"job already has an active run ({active.id})")
            run = JobRun(
                job_id=job.id,
                repository_id=job.repository_id,
                trigger=trigger,
                status="QUEUED",
            )
            session.add(run)
            session.commit()
            return run
        finally:
            session.close()

    def run_now(self, job_id: str, *, trigger: str = "cli", actor: str = "cli") -> JobRun:
        job = self._job(job_id)
        run = self._create_run(job, trigger)
        self._execute(run.id, actor=actor)
        return self.get_run(run.id)

    def start(self, job_id: str, *, trigger: str = "manual", actor: str = "api_token") -> JobRun:
        job = self._job(job_id)
        run = self._create_run(job, trigger)
        thread = threading.Thread(
            target=self._execute,
            args=(run.id,),
            kwargs={"actor": actor},
            name=f"ironclad-run-{run.id[:8]}",
            daemon=True,
        )
        self._threads[run.id] = thread
        thread.start()
        return run

    # -- execution ------------------------------------------------------
    def _job(self, job_id: str) -> BackupJob:
        session = self.factory()
        try:
            job = session.get(BackupJob, job_id)
            if job is None:
                raise LookupError(f"job {job_id} not found")
            return job
        finally:
            session.close()

    def get_run(self, run_id: str) -> JobRun:
        session = self.factory()
        try:
            run = session.get(JobRun, run_id)
            if run is None:
                raise LookupError(f"run {run_id} not found")
            return run
        finally:
            session.close()

    def _update_run(self, run_id: str, **fields: Any) -> None:
        session = self.factory()
        try:
            run = session.get(JobRun, run_id)
            if run is None:
                return
            for key, value in fields.items():
                setattr(run, key, value)
            session.commit()
        finally:
            session.close()

    def _execute(self, run_id: str, *, actor: str) -> None:
        job = None
        repo = None
        repo_lock: FileLock | None = None
        job_lock: FileLock | None = None
        session = self.factory()
        try:
            run = session.get(JobRun, run_id)
            if run is None:
                return
            job = session.get(BackupJob, run.job_id)
            repo = session.get(Repository, run.repository_id)
            if job is None or repo is None:
                run.status = "FAILED"
                run.error_message = "job or repository was removed before the run started"
                run.ended_at = utcnow()
                session.commit()
                return
            job_id = job.id
            repo_id = repo.id
            source_paths = list(job.source_paths)
            tags = [f"ironclad-job:{job.id}", *list(job.tags)]
            exclude = list(job.exclude_patterns)
            include = list(job.include_patterns)
            one_fs = job.one_file_system
            follow = job.follow_symlinks
        finally:
            session.close()

        self.runlog.append(run_id, "system", message="backup run starting")
        missing = [p for p in source_paths if not Path(p).exists()]
        if missing:
            self._finish_failure(
                run_id,
                job_id,
                code="SOURCE_MISSING",
                message=f"source paths are missing: {', '.join(missing)}",
                actor=actor,
            )
            return

        try:
            repo_lock = self.locks.repo_lock(repo_id, timeout=1.0, owner=f"backup:{run_id}")
            repo_lock.acquire()
            job_lock = self.locks.job_lock(job_id, timeout=1.0, owner=f"backup:{run_id}")
            job_lock.acquire()
        except LockBusy as exc:
            self._finish_failure(
                run_id, job_id, code="LOCK_BUSY", message=str(exc), actor=actor
            )
            return

        try:
            adapter = self.repositories.adapter_for(repo)
            capabilities = self.repositories.capabilities()

            def on_start(pid: int) -> None:
                self._update_run(run_id, pid=pid, status="RUNNING", started_at=utcnow())
                self.runlog.append(run_id, "system", message="restic started", pid=pid)

            def on_progress(event: dict[str, Any]) -> None:
                self.runlog.append(run_id, "progress", restic=event, restic_version=capabilities.version.raw)

            summary = adapter.backup(
                source_paths,
                tags=tags,
                exclude_patterns=exclude,
                include_patterns=include,
                one_file_system=one_fs,
                follow_symlinks=follow,
                timeout=self.settings.job_timeout_seconds,
                on_progress=on_progress,
                on_start=on_start,
            )
            self._complete_run(run_id, job_id, summary, actor=actor)
        except EngineError as exc:
            self._finish_failure(
                run_id,
                job_id,
                code=exc.code,
                message=str(exc) + (f" Hint: {exc.hint}" if exc.hint else ""),
                actor=actor,
            )
        except Exception as exc:
            self._finish_failure(
                run_id, job_id, code="INTERNAL_ERROR", message=str(exc), actor=actor
            )
        finally:
            if job_lock is not None:
                job_lock.release()
            if repo_lock is not None:
                repo_lock.release()
            self._threads.pop(run_id, None)

    def _complete_run(self, run_id: str, job_id: str, summary: Any, *, actor: str) -> None:
        session = self.factory()
        try:
            run = session.get(JobRun, run_id)
            if run is None:
                return
            if run.status == "CANCELLED":
                run.ended_at = run.ended_at or utcnow()
                run.log_excerpt_redacted = self.runlog.tail(run_id)[-4000:]
                session.commit()
                return
            status = STATUS_FOR_OUTCOME.get(summary.outcome, "FAILED")
            run.status = status
            run.exit_code = summary.exit_code
            run.snapshot_id = summary.snapshot_id
            run.snapshot_short_id = (summary.snapshot_id or "")[:8] or None
            run.files_new = summary.files_new
            run.files_changed = summary.files_changed
            run.files_unmodified = summary.files_unmodified
            run.data_added_bytes = summary.data_added_bytes
            run.total_files_processed = summary.total_files_processed
            run.total_bytes_processed = summary.total_bytes_processed
            run.duration_seconds = summary.duration_seconds
            run.ended_at = utcnow()
            run.started_at = run.started_at or run.ended_at
            run.error_code = None if status == "SUCCEEDED" else summary.outcome.value
            run.error_message = (
                summary.error_message[:2000] if summary.error_message else None
            )
            run.restic_version = getattr(summary, "restic_version", None)
            run.log_excerpt_redacted = self.runlog.tail(run_id)[-4000:]
            job = session.get(BackupJob, job_id)
            if job is not None and run.trigger != "test":
                job.last_run_id = run.id
                if status == "SUCCEEDED":
                    job.last_full_success_at = run.ended_at
                    job.verification_state = "BACKUP_ONLY"
                elif status == "PARTIAL_SUCCESS":
                    job.verification_state = "PARTIAL_BACKUP"
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="job.run",
                resource_type="job_run",
                resource_id=run.id,
                outcome="SUCCESS" if status == "SUCCEEDED" else "FAILURE",
                metadata={
                    "job_id": job_id,
                    "status": status,
                    "exit_code": summary.exit_code,
                    "snapshot_id": summary.snapshot_id,
                    "partial": status == "PARTIAL_SUCCESS",
                },
            )
            session.commit()
        finally:
            session.close()

    def _finish_failure(self, run_id: str, job_id: str, *, code: str, message: str, actor: str) -> None:
        session = self.factory()
        try:
            run = session.get(JobRun, run_id)
            if run is None:
                return
            if run.status != "CANCELLED":
                run.status = "FAILED"
            run.ended_at = utcnow()
            run.started_at = run.started_at or run.ended_at
            run.error_code = code
            run.error_message = message[:2000]
            run.log_excerpt_redacted = self.runlog.tail(run_id)[-4000:]
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="job.run",
                resource_type="job_run",
                resource_id=run.id,
                outcome="FAILURE",
                metadata={"job_id": job_id, "code": code},
            )
            session.commit()
        finally:
            session.close()
        self.runlog.append(run_id, "error", code=code, message=message)

    # -- cancellation ---------------------------------------------------
    def cancel(self, run_id: str, *, actor: str = "api_token") -> JobRun:
        session = self.factory()
        try:
            run = session.get(JobRun, run_id)
            if run is None:
                raise LookupError(f"run {run_id} not found")
            if run.status not in ACTIVE_STATUSES:
                raise ValueError(f"run is already {run.status}")
            pid = run.pid
            run.status = "CANCELLED"
            run.ended_at = utcnow()
            run.error_code = "CANCELLED_BY_OPERATOR"
            run.error_message = "cancelled by operator"
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="run.cancel",
                resource_type="job_run",
                resource_id=run_id,
                metadata={"job_id": run.job_id, "pid": pid},
            )
            session.commit()
            if pid:
                cancel_process_group(pid)
            return run
        finally:
            session.close()
