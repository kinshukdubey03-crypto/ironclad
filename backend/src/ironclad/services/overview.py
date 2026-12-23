"""Dashboard overview aggregation. Every number comes from stored facts."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import (
    BackupJob,
    HealthFinding,
    JobRun,
    Repository,
    ScheduleState,
    utcnow,
)
from ironclad.services.intelligence import IntelligenceService
from ironclad.services.snapshots import ASSURANCE_LEVELS
from ironclad.services.storage import StorageService

RECENT_LIMIT = 10


class OverviewService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        intelligence: IntelligenceService,
        storage: StorageService,
    ) -> None:
        self.factory = factory
        self.intelligence = intelligence
        self.storage = storage

    def build(self) -> dict[str, Any]:
        session = self.factory()
        try:
            jobs = list(session.scalars(select(BackupJob).order_by(BackupJob.name)).all())
            repos = list(session.scalars(select(Repository).order_by(Repository.name)).all())
            runs = list(
                session.scalars(
                    select(JobRun)
                    .order_by(JobRun.started_at.desc().nullslast())
                    .limit(RECENT_LIMIT)
                ).all()
            )
            findings = list(
                session.scalars(
                    select(HealthFinding)
                    .where(HealthFinding.status.in_(["ACTIVE", "ACKNOWLEDGED"]))
                    .order_by(HealthFinding.last_seen_at.desc())
                    .limit(50)
                ).all()
            )
            schedule_states = {
                state.job_id: state for state in session.scalars(select(ScheduleState)).all()
            }
            assurance_counts = dict.fromkeys(ASSURANCE_LEVELS, 0)
            for job in jobs:
                level = job.verification_state or "UNVERIFIED"
                if level not in assurance_counts:
                    level = "UNVERIFIED"
                assurance_counts[level] += 1
            enabled = [job for job in jobs if job.enabled]
            protected = [
                job
                for job in jobs
                if job.last_full_success_at is not None
                and job.verification_state in {"STRUCTURE_CHECKED", "DATA_CHECKED", "RESTORE_DRILL_PASSED"}
            ]
            partial = [job for job in jobs if job.verification_state == "PARTIAL_BACKUP"]
            never = [job for job in jobs if job.last_full_success_at is None]
            critical = [f for f in findings if f.severity == "CRITICAL"]
            warning = [f for f in findings if f.severity == "WARNING"]
            if critical:
                posture = "CRITICAL"
            elif warning or partial:
                posture = "WARNING"
            elif not jobs:
                posture = "UNKNOWN"
            elif never:
                posture = "WARNING"
            else:
                posture = "HEALTHY"
            return {
                "readiness": {
                    "posture": posture,
                    "jobs_total": len(jobs),
                    "jobs_enabled": len(enabled),
                    "jobs_verified_recoverable": len(protected),
                    "jobs_partial": len(partial),
                    "jobs_never_backed_up": len(never),
                    "critical_findings": len(critical),
                    "warning_findings": len(warning),
                    "note": "A job counts as verified recoverable only after a passing check or restore drill.",
                },
                "assurance_breakdown": assurance_counts,
                "alerts": [
                    {
                        "id": f.id,
                        "rule_id": f.rule_id,
                        "severity": f.severity,
                        "status": f.status,
                        "title": f.title,
                        "explanation": f.explanation,
                        "recommended_action": f.recommended_action,
                        "affected_type": f.affected_type,
                        "affected_id": f.affected_id,
                        "last_seen_at": f.last_seen_at.isoformat(),
                    }
                    for f in findings[:RECENT_LIMIT]
                ],
                "recent_runs": [
                    {
                        "id": r.id,
                        "job_id": r.job_id,
                        "status": r.status,
                        "trigger": r.trigger,
                        "started_at": r.started_at.isoformat() if r.started_at else None,
                        "ended_at": r.ended_at.isoformat() if r.ended_at else None,
                        "snapshot_short_id": r.snapshot_short_id,
                        "files_processed": r.total_files_processed,
                        "bytes_processed": r.total_bytes_processed,
                        "duration_seconds": r.duration_seconds,
                    }
                    for r in runs
                ],
                "jobs": [
                    {
                        "id": job.id,
                        "name": job.name,
                        "enabled": job.enabled,
                        "repository_id": job.repository_id,
                        "last_full_success_at": job.last_full_success_at.isoformat()
                        if job.last_full_success_at
                        else None,
                        "verification_state": job.verification_state,
                        "schedule": {
                            "kind": job.schedule_kind,
                            "enabled": job.schedule_enabled,
                            "expr": job.schedule_expr,
                            "sync_status": schedule_states[job.id].sync_status
                            if job.id in schedule_states
                            else "NOT_INSTALLED",
                        },
                    }
                    for job in jobs
                ],
                "repositories": [
                    {
                        "id": repo.id,
                        "name": repo.name,
                        "availability_state": repo.availability_state,
                        "snapshot_count": repo.snapshot_count,
                        "location": repo.location,
                    }
                    for repo in repos
                ],
                "rpo_rto": {
                    "rpo": self.intelligence.rpo(jobs[0].id) if jobs else None,
                    "system": self.intelligence.overview()["system_rpo"],
                },
                "storage": self.storage.overview(),
                "generated_at": utcnow().isoformat() + "Z",
            }
        finally:
            session.close()
