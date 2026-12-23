"""Snapshot listing, assurance annotation and lazy tree browsing."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import BackupJob, JobRun, Repository, RestoreTest, Verification, utcnow
from ironclad.engines.base import EngineError, Snapshot
from ironclad.security.paths import PathValidationError, validate_snapshot_id
from ironclad.services.repositories import RepositoryService

ASSURANCE_LEVELS = (
    "UNVERIFIED",
    "BACKUP_ONLY",
    "PARTIAL_BACKUP",
    "STRUCTURE_CHECKED",
    "DATA_CHECKED",
    "RESTORE_DRILL_PASSED",
    "VERIFICATION_OVERDUE",
    "VERIFICATION_FAILED",
)


class SnapshotService:
    def __init__(self, factory: sessionmaker[Session], repositories: RepositoryService) -> None:
        self.factory = factory
        self.repositories = repositories

    def list_for_repo(
        self,
        repo_id: str,
        *,
        job_id: str | None = None,
        tags: list[str] | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            job: BackupJob | None = None
            if job_id:
                job = session.get(BackupJob, job_id)
                if job is None:
                    raise LookupError(f"job {job_id} not found")
        finally:
            session.close()
        adapter = self.repositories.adapter_for(repo)
        filter_tags = list(tags or [])
        if job is not None:
            filter_tags = [f"ironclad-job:{job.id}", *filter_tags]
        result = adapter.snapshots(tags=filter_tags or None)
        if result.outcome.value in {"REPOSITORY_NOT_FOUND", "INVALID_CREDENTIALS"}:
            raise EngineError(result.error or "cannot list snapshots", code=result.outcome.value)
        snapshots = sorted(result.snapshots, key=lambda s: s.time, reverse=True)[:limit]
        return [self._annotate(snap, job_id=job_id) for snap in snapshots]

    def _annotate(self, snapshot: Snapshot, *, job_id: str | None) -> dict[str, Any]:
        data = snapshot.to_dict()
        session = self.factory()
        try:
            run = session.scalars(
                select(JobRun).where(JobRun.snapshot_id == snapshot.id)
            ).first()
            assurance = "UNVERIFIED"
            last_verified: str | None = None
            if run is not None:
                if run.status == "PARTIAL_SUCCESS":
                    assurance = "PARTIAL_BACKUP"
                elif run.status == "SUCCEEDED":
                    assurance = "BACKUP_ONLY"
                if run.exit_code == 3:
                    assurance = "PARTIAL_BACKUP"
            verifications = session.scalars(
                select(Verification)
                .where(
                    Verification.snapshot_id == snapshot.id,
                    Verification.status.in_(["PASSED", "FAILED"]),
                )
                .order_by(Verification.ended_at.desc())
            ).all()
            job = session.get(BackupJob, run.job_id) if run else None
            interval = job.verification_interval_seconds if job else None
            drill_interval = job.restore_drill_interval_seconds if job else None
            drill = session.scalars(
                select(RestoreTest)
                .where(
                    RestoreTest.snapshot_id == snapshot.id,
                    RestoreTest.status == "PASSED",
                )
                .order_by(RestoreTest.ended_at.desc())
            ).first()
            failed = [v for v in verifications if v.status == "FAILED"]
            passed = [v for v in verifications if v.status == "PASSED"]
            if failed:
                assurance = "VERIFICATION_FAILED"
            elif drill is not None:
                assurance = "RESTORE_DRILL_PASSED"
            elif passed:
                modes = {v.mode for v in passed}
                assurance = "DATA_CHECKED" if modes & {"read_data_subset", "read_data_full"} else "STRUCTURE_CHECKED"
            if passed and interval and interval > 0:
                latest = passed[0].ended_at
                if latest and (utcnow() - latest).total_seconds() > interval:
                    assurance = "VERIFICATION_OVERDUE"
            drill_stale = (
                drill is not None
                and drill.ended_at is not None
                and drill_interval is not None
                and drill_interval > 0
                and (utcnow() - drill.ended_at).total_seconds() > drill_interval
            )
            if drill_stale and assurance == "RESTORE_DRILL_PASSED":
                assurance = "VERIFICATION_OVERDUE"
            if verifications:
                last_verified = (verifications[0].ended_at or verifications[0].started_at or utcnow()).isoformat()
            data.update(
                {
                    "assurance": assurance,
                    "job_id": run.job_id if run else job_id,
                    "run_id": run.id if run else None,
                    "last_verified_at": last_verified,
                    "size_bytes": (snapshot.summary or {}).get("total_bytes_processed"),
                }
            )
            return data
        finally:
            session.close()

    def get(self, repo_id: str, snapshot_id: str) -> dict[str, Any]:
        validate_snapshot_id(snapshot_id, allow_latest=True)
        items = self.list_for_repo(repo_id, limit=1000)
        for item in items:
            if item["id"] == snapshot_id or item["short_id"] == snapshot_id:
                return item
        raise LookupError(f"snapshot {snapshot_id} not found in repository {repo_id}")

    def browse(
        self,
        repo_id: str,
        snapshot_id: str,
        *,
        path: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> dict[str, Any]:
        validate_snapshot_id(snapshot_id, allow_latest=True)
        if path and (path.startswith("-") or ".." in path.split("/")):
            raise PathValidationError("invalid snapshot path")
        repo = self.repositories.get(repo_id)
        adapter = self.repositories.adapter_for(repo)
        entries, truncated = adapter.ls(snapshot_id, path, limit=limit + offset + 1)
        window = entries[offset : offset + limit]
        return {
            "snapshot_id": snapshot_id,
            "path": path or "/",
            "entries": [entry.to_dict() for entry in window],
            "total_seen": len(entries),
            "truncated": truncated or len(entries) > offset + limit,
            "limit": limit,
            "offset": offset,
        }
