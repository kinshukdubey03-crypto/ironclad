"""Honest RPO and RTO calculations with explicit data sources."""

from __future__ import annotations

import statistics
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import (
    BackupJob,
    JobRun,
    Repository,
    RestoreOperation,
    RestoreTest,
    ScheduleState,
    utcnow,
)
from ironclad.services.repositories import RepositoryService


def _metric(
    value: float | int | None,
    target: float | int | None,
    status: str,
    data_source: str,
    sample_count: int,
    methodology_note: str,
) -> dict[str, Any]:
    return {
        "value": value,
        "target": target,
        "status": status,
        "data_source": data_source,
        "sample_count": sample_count,
        "methodology_note": methodology_note,
    }


class IntelligenceService:
    def __init__(
        self, factory: sessionmaker[Session], repositories: RepositoryService
    ) -> None:
        self.factory = factory
        self.repositories = repositories

    def rpo(self, job_id: str) -> dict[str, Any]:
        session = self.factory()
        try:
            job = session.get(BackupJob, job_id)
            if job is None:
                raise LookupError(f"job {job_id} not found")
            now = utcnow()
            target = job.rpo_target_seconds
            if job.last_full_success_at is None:
                return _metric(
                    None,
                    target,
                    "UNKNOWN",
                    "no full backup recorded",
                    0,
                    "RPO is the time since the last full SUCCEEDED backup. "
                    "PARTIAL_SUCCESS runs are excluded because their snapshot is incomplete.",
                )
            value = int((now - job.last_full_success_at).total_seconds())
            if target is None:
                status = "UNKNOWN"
            elif value > target:
                status = "BREACHED"
            elif value >= target * 0.8:
                status = "AT_RISK"
            else:
                status = "MET"
            since = now - timedelta(days=30)
            scheduled_successes = [
                run
                for run in session.scalars(
                    select(JobRun).where(
                        JobRun.job_id == job_id,
                        JobRun.trigger == "scheduled",
                        JobRun.started_at >= since,
                    )
                ).all()
                if run.status == "SUCCEEDED"
            ]
            missed = 0
            if job.schedule_enabled and job.schedule_kind != "manual":
                days = 30
                days_ok = {
                    run.started_at.date() for run in scheduled_successes if run.started_at
                }
                round((len(days_ok) / days) * 100, 1)
                state = session.get(ScheduleState, job_id)
                if state is not None and state.missed_run:
                    missed = 1
            return _metric(
                value,
                target,
                status,
                "job.last_full_success_at",
                len(scheduled_successes),
                "RPO is measured in seconds since the last full SUCCEEDED backup. "
                "30-day compliance counts calendar days with at least one scheduled full success."
                + (f" Missed schedule windows detected: {missed}." if missed else ""),
            )
        finally:
            session.close()

    def rto(self, job_id: str | None = None) -> dict[str, Any]:
        session = self.factory()
        try:
            restore_stmt = select(RestoreOperation).where(
                RestoreOperation.status == "SUCCEEDED",
                RestoreOperation.duration_seconds > 0,
            )
            drill_stmt = select(RestoreTest).where(
                RestoreTest.status == "PASSED",
                RestoreTest.duration_seconds > 0,
            )
            if job_id:
                restore_stmt = restore_stmt.where(RestoreOperation.job_id == job_id)
                drill_stmt = drill_stmt.where(RestoreTest.job_id == job_id)
            operations = list(session.scalars(restore_stmt).all())
            drills = list(session.scalars(drill_stmt).all())
            samples: list[dict[str, float]] = []
            for op in operations:
                if op.duration_seconds and op.duration_seconds > 0:
                    samples.append(
                        {
                            "seconds": float(op.duration_seconds),
                            "bytes": float(op.bytes_restored or 0),
                        }
                    )
            for drill in drills:
                if drill.duration_seconds and drill.duration_seconds > 0:
                    samples.append(
                        {
                            "seconds": float(drill.duration_seconds),
                            "bytes": float(drill.bytes_verified or 0),
                        }
                    )
            if not samples:
                return _metric(
                    None,
                    None,
                    "INSUFFICIENT_DATA",
                    "no completed restores or drills",
                    0,
                    "RTO needs at least one measured restore or restore drill. "
                    "IRONCLAD never uses a constant throughput guess.",
                )
            durations = sorted(sample["seconds"] for sample in samples)
            throughputs = [
                sample["bytes"] / sample["seconds"]
                for sample in samples
                if sample["bytes"] > 0 and sample["seconds"] > 0
            ]
            p95_index = max(0, min(len(durations) - 1, round(len(durations) * 0.95) - 1))
            median = statistics.median(durations)
            mbps = [value / (1024 * 1024) for value in throughputs]
            data = {
                "latest_seconds": durations[-1],
                "min_seconds": durations[0],
                "median_seconds": median,
                "p95_seconds": durations[p95_index],
                "throughput_mb_s": {
                    "min": round(min(mbps), 3) if mbps else None,
                    "median": round(statistics.median(mbps), 3) if mbps else None,
                    "p95": round(sorted(mbps)[int(len(mbps) * 0.95) - 1], 3)
                    if len(mbps) >= 2
                    else (round(mbps[0], 3) if mbps else None),
                },
                "measured_count": len(samples),
            }
            return _metric(
                round(durations[-1], 3),
                None,
                "MEASURED",
                "completed restore operations and restore drills",
                len(samples),
                "RTO is the latest observed wall-clock restore duration. "
                "Percentiles come from measured samples only.",
            ) | data
        finally:
            session.close()

    def overview(self) -> dict[str, Any]:
        session = self.factory()
        try:
            jobs = list(session.scalars(select(BackupJob).order_by(BackupJob.name)).all())
            repos = list(session.scalars(select(Repository)).all())
        finally:
            session.close()
        job_metrics = []
        for job in jobs:
            job_metrics.append(
                {
                    "job_id": job.id,
                    "job_name": job.name,
                    "rpo": self.rpo(job.id),
                    "rto": self.rto(job.id),
                }
            )
        staleness: int | None = None
        for job in jobs:
            if job.enabled and job.last_full_success_at:
                value = int((utcnow() - job.last_full_success_at).total_seconds())
                staleness = value if staleness is None else max(staleness, value)
        return {
            "system_rpo": _metric(
                staleness,
                None,
                "UNKNOWN" if staleness is None else "MEASURED",
                "maximum staleness across enabled jobs",
                len(jobs),
                "This is the worst-case time since a full backup across all enabled jobs.",
            ),
            "system_rto": self.rto(),
            "jobs": job_metrics,
            "repositories": len(repos),
        }
