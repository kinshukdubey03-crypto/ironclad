"""Backup job configuration, validation and lifecycle."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import (
    BackupJob,
    JobRun,
    Repository,
    RestoreOperation,
    RestoreTest,
    RetentionOperation,
    ScheduleState,
    Verification,
    utcnow,
)
from ironclad.scheduling.calendar import ScheduleError, validate_schedule
from ironclad.security.paths import (
    PathValidationError,
    validate_job_id,
    validate_pattern,
    validate_source_path,
    validate_tag,
)
from ironclad.services import audit

RESERVED_TAG_PREFIX = "ironclad-job:"


def validate_tags(tags: list[str]) -> list[str]:
    cleaned: list[str] = []
    for tag in tags:
        validate_tag(tag)
        if tag.startswith(RESERVED_TAG_PREFIX):
            raise PathValidationError("tags may not start with 'ironclad-job:'")
        if tag not in cleaned:
            cleaned.append(tag)
    return cleaned


def validate_patterns(patterns: list[str], *, field: str) -> list[str]:
    cleaned: list[str] = []
    for pattern in patterns:
        validate_pattern(pattern, field=field)
        if pattern not in cleaned:
            cleaned.append(pattern)
    return cleaned


class JobService:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.factory = factory

    def list_all(self) -> list[BackupJob]:
        session = self.factory()
        try:
            return list(session.scalars(select(BackupJob).order_by(BackupJob.name)).all())
        finally:
            session.close()

    def get(self, job_id: str) -> BackupJob:
        validate_job_id(job_id)
        session = self.factory()
        try:
            job = session.get(BackupJob, job_id)
            if job is None:
                raise LookupError(f"job {job_id} not found")
            return job
        finally:
            session.close()

    def create(
        self,
        *,
        name: str,
        repository_id: str,
        source_paths: list[str],
        description: str = "",
        exclude_patterns: list[str] | None = None,
        include_patterns: list[str] | None = None,
        tags: list[str] | None = None,
        one_file_system: bool = False,
        follow_symlinks: bool = False,
        schedule_enabled: bool = False,
        schedule_kind: str = "manual",
        schedule_expr: str | None = None,
        rpo_target_seconds: int | None = None,
        verification_interval_seconds: int | None = None,
        restore_drill_interval_seconds: int | None = None,
        retention_policy: dict[str, Any] | None = None,
        enabled: bool = True,
        actor: str = "system",
    ) -> BackupJob:
        name = name.strip()
        if not name or len(name) > 128:
            raise ValueError("job name must be 1-128 characters")
        if not source_paths:
            raise ValueError("a job needs at least one source path")
        resolved_paths = [str(validate_source_path(path)) for path in source_paths]
        validate_tags(tags or [])
        validate_patterns(exclude_patterns or [], field="exclude pattern")
        validate_patterns(include_patterns or [], field="include pattern")
        if schedule_kind != "manual":
            validate_schedule(schedule_kind, schedule_expr, check_systemd=False)
        if rpo_target_seconds is not None and rpo_target_seconds <= 0:
            raise ValueError("rpo_target_seconds must be positive")
        from ironclad.services.retention import validate_policy

        policy = validate_policy(retention_policy or {})

        session = self.factory()
        try:
            repo = session.get(Repository, repository_id)
            if repo is None:
                raise LookupError(f"repository {repository_id} not found")
            job = BackupJob(
                name=name,
                description=description[:2000],
                repository_id=repository_id,
                source_paths=resolved_paths,
                exclude_patterns=exclude_patterns or [],
                include_patterns=include_patterns or [],
                one_file_system=one_file_system,
                follow_symlinks=follow_symlinks,
                tags=tags or [],
                schedule_enabled=schedule_enabled,
                schedule_kind=schedule_kind,
                schedule_expr=schedule_expr,
                rpo_target_seconds=rpo_target_seconds,
                verification_interval_seconds=verification_interval_seconds,
                restore_drill_interval_seconds=restore_drill_interval_seconds,
                retention_policy=policy,
                enabled=enabled,
            )
            session.add(job)
            try:
                session.flush()
            except IntegrityError as exc:
                session.rollback()
                raise ValueError(f"job name {name!r} already exists") from exc
            session.add(
                ScheduleState(
                    job_id=job.id,
                    scheduler_backend="manual" if not schedule_enabled else "systemd_user",
                    sync_status="NOT_INSTALLED",
                )
            )
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="job.create",
                resource_type="job",
                resource_id=job.id,
                metadata={"name": name, "repository_id": repository_id},
            )
            session.commit()
            return job
        finally:
            session.close()

    def update(self, job_id: str, changes: dict[str, Any], *, actor: str = "system") -> BackupJob:
        validate_job_id(job_id)
        session = self.factory()
        try:
            job = session.get(BackupJob, job_id)
            if job is None:
                raise LookupError(f"job {job_id} not found")
            if "source_paths" in changes:
                paths = changes["source_paths"] or []
                if not paths:
                    raise ValueError("a job needs at least one source path")
                changes["source_paths"] = [str(validate_source_path(p)) for p in paths]
            if "tags" in changes:
                changes["tags"] = validate_tags(changes["tags"] or [])
            if "exclude_patterns" in changes:
                changes["exclude_patterns"] = validate_patterns(
                    changes["exclude_patterns"] or [], field="exclude pattern"
                )
            if "include_patterns" in changes:
                changes["include_patterns"] = validate_patterns(
                    changes["include_patterns"] or [], field="include pattern"
                )
            if "schedule_kind" in changes or "schedule_expr" in changes:
                kind = changes.get("schedule_kind", job.schedule_kind)
                expr = changes.get("schedule_expr", job.schedule_expr)
                if kind != "manual":
                    validate_schedule(kind, expr, check_systemd=False)
            if "retention_policy" in changes:
                from ironclad.services.retention import validate_policy

                changes["retention_policy"] = validate_policy(changes["retention_policy"] or {})
            allowed = {
                "name", "description", "source_paths", "exclude_patterns", "include_patterns",
                "one_file_system", "follow_symlinks", "tags", "schedule_enabled",
                "schedule_kind", "schedule_expr", "rpo_target_seconds",
                "verification_interval_seconds", "restore_drill_interval_seconds",
                "retention_policy", "enabled", "repository_id",
            }
            for key, value in changes.items():
                if key in allowed and value is not None:
                    setattr(job, key, value)
            job.updated_at = utcnow()
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="job.update",
                resource_type="job",
                resource_id=job.id,
                metadata={"fields": sorted(changes.keys())},
            )
            session.commit()
            return job
        finally:
            session.close()

    def set_enabled(self, job_id: str, enabled: bool, *, actor: str = "system") -> BackupJob:
        return self.update(job_id, {"enabled": enabled}, actor=actor)

    def delete(self, job_id: str, *, confirm: bool = False, actor: str = "system") -> None:
        if not confirm:
            raise ValueError("deleting a job requires confirmation")
        validate_job_id(job_id)
        from ironclad.services.retention import validate_policy  # noqa: F401

        session = self.factory()
        try:
            job = session.get(BackupJob, job_id)
            if job is None:
                raise LookupError(f"job {job_id} not found")
            session.execute(delete(JobRun).where(JobRun.job_id == job_id))
            session.execute(delete(ScheduleState).where(ScheduleState.job_id == job_id))
            session.execute(delete(Verification).where(Verification.job_id == job_id))
            session.execute(delete(RestoreOperation).where(RestoreOperation.job_id == job_id))
            session.execute(delete(RestoreTest).where(RestoreTest.job_id == job_id))
            session.execute(delete(RetentionOperation).where(RetentionOperation.job_id == job_id))
            session.delete(job)
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="job.delete",
                resource_type="job",
                resource_id=job_id,
                metadata={"history_deleted": True, "repository_data_deleted": False},
            )
            session.commit()
        finally:
            session.close()

    def runs(self, job_id: str, *, limit: int = 50, offset: int = 0) -> list[JobRun]:
        session = self.factory()
        try:
            stmt = (
                select(JobRun)
                .where(JobRun.job_id == job_id)
                .order_by(JobRun.started_at.desc().nullslast())
                .offset(offset)
                .limit(limit)
            )
            return list(session.scalars(stmt).all())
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

    def schedule_state(self, job_id: str) -> ScheduleState | None:
        session = self.factory()
        try:
            return session.get(ScheduleState, job_id)
        finally:
            session.close()

    def validate_schedule(self, job_id: str, *, check_systemd: bool = True) -> None:
        job = self.get(job_id)
        try:
            validate_schedule(job.schedule_kind, job.schedule_expr, check_systemd=check_systemd)
        except ScheduleError:
            raise
