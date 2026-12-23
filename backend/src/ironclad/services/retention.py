"""Retention policy validation, mandatory previews and guarded apply."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import BackupJob, Repository, RetentionOperation, utcnow
from ironclad.engines.base import EngineError
from ironclad.locking.locks import LockBusy, LockManager
from ironclad.security.secrets import hash_token
from ironclad.services import audit
from ironclad.services.preview import PreviewTokenError, consume_token, issue_token
from ironclad.services.repositories import RepositoryService

KEEP_KEYS = (
    "keep_last",
    "keep_hourly",
    "keep_daily",
    "keep_weekly",
    "keep_monthly",
    "keep_yearly",
)
DURATION_RE = re.compile(r"^(\d+)([hdmy])$")


class RetentionError(ValueError):
    pass


def validate_policy(policy: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(policy, dict):
        raise RetentionError("retention policy must be an object")
    unknown = set(policy) - set(KEEP_KEYS) - {"keep_within"}
    if unknown:
        raise RetentionError(f"unknown retention keys: {', '.join(sorted(unknown))}")
    cleaned: dict[str, Any] = {}
    for key in KEEP_KEYS:
        if key in policy and policy[key] is not None:
            value = policy[key]
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise RetentionError(f"{key} must be a non-negative integer")
            cleaned[key] = value
    if policy.get("keep_within"):
        value = str(policy["keep_within"])
        if value.endswith("w"):
            raise RetentionError("keep_within does not support weeks; use days, e.g. 7d")
        if not DURATION_RE.fullmatch(value):
            raise RetentionError(
                "keep_within must look like 30d, 12h, 6m or 2y"
            )
        cleaned["keep_within"] = value
    return cleaned


def zero_keep(policy: dict[str, Any]) -> bool:
    return not any(policy.get(key) for key in KEEP_KEYS) and not policy.get("keep_within")


class RetentionService:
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

    def _context(self, repo_id: str, job_id: str | None) -> tuple[Repository, BackupJob | None, str]:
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
                if job.repository_id != repo_id:
                    raise ValueError("job does not belong to this repository")
            tag = f"ironclad-job:{job.id}" if job else ""
            return repo, job, tag
        finally:
            session.close()

    def preview(
        self,
        *,
        repo_id: str,
        job_id: str | None,
        policy: dict[str, Any],
        prune: bool = False,
        actor: str = "api_token",
    ) -> dict[str, Any]:
        policy = validate_policy(policy)
        repo, _job, tag = self._context(repo_id, job_id)
        if not tag:
            raise RetentionError(
                "retention targets a specific job so snapshots from other jobs are never removed"
            )
        if zero_keep(policy):
            raise RetentionError(
                "a policy that keeps nothing is blocked; set at least one keep rule"
            )
        adapter = self.repositories.adapter_for(repo)
        result = adapter.forget(policy, job_tag=tag, dry_run=True)
        if result.outcome.value == "REPOSITORY_LOCKED":
            raise EngineError("repository is locked", code="REPOSITORY_LOCKED")
        payload = {
            "repository_id": repo_id,
            "job_id": job_id,
            "policy": policy,
            "prune": prune,
            "removed": sorted(result.removed),
        }
        session = self.factory()
        try:
            operation = RetentionOperation(
                repository_id=repo_id,
                job_id=job_id,
                policy=policy,
                mode="dry_run",
                prune_requested=prune,
                snapshots_kept_count=len(result.kept),
                snapshots_removed_count=len(result.removed),
                removed_snapshot_ids=sorted(result.removed),
                status="PREVIEWED" if result.outcome.value != "FAILED" else "FAILED",
                exit_code=result.exit_code,
                started_at=utcnow(),
                ended_at=utcnow(),
                details=result.details,
                error_message=None if result.outcome.value != "FAILED" else "restic forget preview failed",
            )
            session.add(operation)
            session.flush()
            token, token_row = issue_token(
                session,
                action_type="retention_apply",
                payload=payload,
                ttl_seconds=self.settings.preview_token_ttl_seconds,
            )
            operation.preview_token_hash = token_row.token_hash
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="retention.preview",
                resource_type="retention_operation",
                resource_id=operation.id,
                metadata={
                    "job_id": job_id,
                    "removed": len(result.removed),
                    "kept": len(result.kept),
                    "policy": policy,
                },
            )
            session.commit()
            return {
                "operation_id": operation.id,
                "preview_token": token,
                "expires_at": token_row.expires_at.isoformat(),
                "policy": policy,
                "kept_count": len(result.kept),
                "removed_count": len(result.removed),
                "removed_snapshot_ids": sorted(result.removed),
                "prune_requested": prune,
                "outcome": result.outcome.value,
                "exit_code": result.exit_code,
                "zero_keep_blocked": False,
            }
        finally:
            session.close()

    def apply(
        self,
        *,
        repo_id: str,
        job_id: str,
        policy: dict[str, Any],
        prune: bool,
        preview_token: str,
        allow_zero_keep: bool = False,
        confirm: bool = False,
        actor: str = "api_token",
    ) -> dict[str, Any]:
        policy = validate_policy(policy)
        if zero_keep(policy) and not (allow_zero_keep and confirm):
            raise RetentionError(
                "zero-keep guard: this would remove every snapshot for the job. "
                "Set allow_zero_keep and confirm to override."
            )
        repo, job, tag = self._context(repo_id, job_id)
        if job is None:
            raise RetentionError("retention requires a job")
        payload = {
            "repository_id": repo_id,
            "job_id": job_id,
            "policy": policy,
            "prune": prune,
            "removed": self._preview_removed(preview_token, repo_id, job_id, policy, prune),
        }
        session = self.factory()
        try:
            try:
                consume_token(
                    session,
                    token=preview_token,
                    action_type="retention_apply",
                    payload=payload,
                )
            except PreviewTokenError as exc:
                session.rollback()
                raise RetentionError(str(exc)) from exc
            operation = RetentionOperation(
                repository_id=repo_id,
                job_id=job_id,
                policy=policy,
                mode="apply",
                prune_requested=prune,
                preview_token_hash=hash_token(preview_token),
                status="RUNNING",
                started_at=utcnow(),
            )
            session.add(operation)
            session.commit()
            operation_id = operation.id
        finally:
            session.close()

        lock = self.locks.repo_lock(repo_id, timeout=1.0, owner=f"retention:{operation_id}")
        try:
            lock.acquire()
        except LockBusy as exc:
            self._finish(operation_id, status="FAILED", error=str(exc))
            raise RetentionError(str(exc)) from exc
        try:
            adapter = self.repositories.adapter_for(repo)
            result = adapter.forget(policy, job_tag=tag, dry_run=False)
            status = "SUCCEEDED" if result.outcome.value in {"SUCCEEDED", "PARTIAL_SUCCESS"} else "FAILED"
            reclaimed = None
            prune_details: dict[str, Any] = {}
            if status == "SUCCEEDED" and prune:
                prune_result = adapter.prune()
                reclaimed = prune_result.reclaimed_bytes
                prune_details = prune_result.details
                if prune_result.outcome.value != "SUCCEEDED":
                    status = "PARTIAL_SUCCESS"
            self._finish(
                operation_id,
                status=status,
                exit_code=result.exit_code,
                kept=len(result.kept),
                removed=result.removed,
                reclaimed=reclaimed,
                details={"forget": result.details, "prune": prune_details},
            )
            return {
                "operation_id": operation_id,
                "status": status,
                "kept_count": len(result.kept),
                "removed_count": len(result.removed),
                "removed_snapshot_ids": result.removed,
                "reclaimed_bytes": reclaimed,
            }
        except Exception as exc:
            self._finish(operation_id, status="FAILED", error=str(exc))
            raise
        finally:
            lock.release()

    def _preview_removed(
        self, token: str, repo_id: str, job_id: str, policy: dict[str, Any], prune: bool
    ) -> list[str]:
        session = self.factory()
        try:
            from ironclad.db.models import PreviewToken
            from ironclad.security.secrets import hash_token

            stored = session.get(PreviewToken, hash_token(token))
            if stored is None:
                raise RetentionError("preview token is not recognised")
            operation = session.scalars(
                select(RetentionOperation).where(
                    RetentionOperation.preview_token_hash == stored.token_hash
                )
            ).first()
            if operation is None:
                raise RetentionError("no preview is associated with this token")
            return list(operation.removed_snapshot_ids)
        finally:
            session.close()

    def _finish(
        self,
        operation_id: str,
        *,
        status: str,
        exit_code: int | None = None,
        kept: int | None = None,
        removed: list[str] | None = None,
        reclaimed: int | None = None,
        details: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        session = self.factory()
        try:
            operation = session.get(RetentionOperation, operation_id)
            if operation is None:
                return
            operation.status = status
            operation.exit_code = exit_code
            if kept is not None:
                operation.snapshots_kept_count = kept
            if removed is not None:
                operation.snapshots_removed_count = len(removed)
                operation.removed_snapshot_ids = removed
            operation.reclaimed_bytes = reclaimed
            operation.details = {**(operation.details or {}), **(details or {})}
            operation.error_message = error
            operation.ended_at = utcnow()
            audit.record(
                session,
                actor="scheduler",
                action="retention.apply",
                resource_type="retention_operation",
                resource_id=operation_id,
                outcome="SUCCESS" if status in {"SUCCEEDED", "PARTIAL_SUCCESS"} else "FAILURE",
                metadata={"removed": len(removed or []), "status": status},
            )
            session.commit()
        finally:
            session.close()

    def history(self, *, repo_id: str | None = None, limit: int = 50) -> list[RetentionOperation]:
        session = self.factory()
        try:
            stmt = select(RetentionOperation).order_by(RetentionOperation.started_at.desc()).limit(limit)
            if repo_id:
                stmt = stmt.where(RetentionOperation.repository_id == repo_id)
            return list(session.scalars(stmt).all())
        finally:
            session.close()
