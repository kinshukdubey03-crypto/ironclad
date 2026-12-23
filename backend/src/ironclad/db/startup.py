"""Startup reconciliation for orphaned runs and stale state."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import AuditEvent, HealthFinding, JobRun, RestoreOperation, utcnow


def reconcile_orphans(factory: sessionmaker[Session]) -> dict[str, int]:
    """Mark RUNNING rows left by a crash as INTERRUPTED and record an audit event."""
    counts = {"job_runs": 0, "restore_operations": 0}
    session = factory()
    try:
        runs = session.scalars(select(JobRun).where(JobRun.status == "RUNNING")).all()
        for run in runs:
            run.status = "INTERRUPTED"
            run.ended_at = utcnow()
            run.error_code = "PROCESS_RESTART"
            run.error_message = "IRONCLAD restarted while this run was active."
            counts["job_runs"] += 1
            session.add(
                AuditEvent(
                    actor="system",
                    action="run.reconciled_interrupted",
                    resource_type="job_run",
                    resource_id=run.id,
                    outcome="SUCCESS",
                    metadata_redacted={"job_id": run.job_id},
                )
            )
            session.add(
                HealthFinding(
                    rule_id="H-014",
                    fingerprint=f"interrupted:{run.id}",
                    severity="WARNING",
                    status="ACTIVE",
                    title="Backup run was interrupted by a restart",
                    explanation=(
                        "The IRONCLAD process restarted while this backup run was active. "
                        "The snapshot is unverified."
                    ),
                    evidence={"run_id": run.id, "job_id": run.job_id},
                    affected_type="job",
                    affected_id=run.job_id,
                    recommended_action="Run the job again, then verify the new snapshot.",
                )
            )
        restores = session.scalars(
            select(RestoreOperation).where(RestoreOperation.status == "RUNNING")
        ).all()
        for restore in restores:
            restore.status = "FAILED"
            restore.ended_at = utcnow()
            restore.error_message = "IRONCLAD restarted while this restore was active."
            counts["restore_operations"] += 1
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return counts


def prune_expired_preview_tokens(session: Session, *, ttl_extra_hours: int = 24) -> int:
    from ironclad.db.models import PreviewToken

    cutoff = utcnow() - timedelta(hours=ttl_extra_hours)
    tokens = session.scalars(
        select(PreviewToken).where(PreviewToken.created_at < cutoff)
    ).all()
    for token in tokens:
        session.delete(token)
    return len(tokens)
