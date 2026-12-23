"""Guided restore: preview, single-use confirmation, execute and report."""

from __future__ import annotations

import fnmatch
import hashlib
import os
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import Repository, RestoreOperation, utcnow
from ironclad.engines.base import EngineError, Outcome
from ironclad.locking.locks import LockBusy, LockManager
from ironclad.security.paths import (
    assert_safe_destination,
    validate_absolute_target,
    validate_pattern,
    validate_snapshot_id,
)
from ironclad.security.secrets import hash_token
from ironclad.services import audit
from ironclad.services.preview import PreviewTokenError, consume_token, issue_token
from ironclad.services.repositories import RepositoryService

OVERWRITE_MODES = {"never", "if-changed", "if-newer", "always"}
MAX_CONFLICT_SAMPLE = 50


class RestoreError(RuntimeError):
    pass


class RestoreService:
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

    # -- helpers --------------------------------------------------------
    @staticmethod
    def _normalise(
        *,
        repository_id: str,
        snapshot_id: str,
        target_path: str,
        overwrite: str,
        subpath: str | None,
        include_patterns: list[str],
        exclude_patterns: list[str],
        delete: bool,
        verify: bool,
        sparse: bool,
        operation_id: str | None = None,
    ) -> dict[str, Any]:
        if overwrite not in OVERWRITE_MODES:
            raise ValueError("overwrite must be never, if-changed, if-newer or always")
        if delete and not (include_patterns or exclude_patterns):
            raise RestoreError("--delete requires include or exclude patterns")
        validate_snapshot_id(snapshot_id, allow_latest=True)
        target = validate_absolute_target(target_path)
        payload: dict[str, Any] = {
            "repository_id": repository_id,
            "snapshot_id": snapshot_id,
            "target_path": str(target),
            "overwrite": overwrite,
            "subpath": subpath or None,
            "include_patterns": sorted(include_patterns),
            "exclude_patterns": sorted(exclude_patterns),
            "delete": bool(delete),
            "verify": bool(verify),
            "sparse": bool(sparse),
        }
        if operation_id:
            payload["operation_id"] = operation_id
        return payload

    def _repo(self, repo_id: str) -> Repository:
        return self.repositories.get(repo_id)

    def _check_target(
        self, target: Path, *, repo: Repository, needed: int
    ) -> dict[str, Any]:
        assert_safe_destination(target, repository_path=Path(repo.location))
        if target.exists() and not target.is_dir():
            raise RestoreError(f"restore target exists and is not a directory: {target}")
        existing = target
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        if not os.access(existing, os.W_OK | os.X_OK):
            raise RestoreError(f"restore target is not writable: {existing}")
        facts: dict[str, Any] = {"exists": target.exists(), "ancestor": str(existing)}
        try:
            stat = os.statvfs(existing)
            free = stat.f_bavail * stat.f_frsize
            facts["free_bytes"] = free
            if needed and free < needed:
                raise RestoreError(
                    f"not enough free space: {needed} bytes needed, {free} bytes free at {existing}"
                )
        except OSError as exc:
            facts["statvfs_error"] = str(exc)
        return facts

    def _list_entries(self, repo: Repository, snapshot_id: str, subpath: str | None) -> list[Any]:
        adapter = self.repositories.adapter_for(repo)
        entries, _truncated = adapter.ls(snapshot_id, subpath, limit=20000)
        return [entry for entry in entries if entry.type == "file"]

    @staticmethod
    def _matches(entry_path: str, include: list[str], exclude: list[str]) -> bool:
        if include and not any(fnmatch.fnmatch(entry_path, pat) for pat in include):
            return False
        return not any(fnmatch.fnmatch(entry_path, pat) for pat in exclude)

    # -- preview --------------------------------------------------------
    def preview(
        self,
        *,
        repository_id: str,
        snapshot_id: str,
        target_path: str,
        overwrite: str = "never",
        subpath: str | None = None,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
        delete: bool = False,
        verify: bool = True,
        sparse: bool = True,
        actor: str = "api_token",
    ) -> dict[str, Any]:
        include = [validate_pattern(p, field="include pattern") for p in (include_patterns or [])]
        exclude = [validate_pattern(p, field="exclude pattern") for p in (exclude_patterns or [])]
        normalized = self._normalise(
            repository_id=repository_id,
            snapshot_id=snapshot_id,
            target_path=target_path,
            overwrite=overwrite,
            subpath=subpath,
            include_patterns=include,
            exclude_patterns=exclude,
            delete=delete,
            verify=verify,
            sparse=sparse,
        )
        repo = self._repo(repository_id)
        target = Path(normalized["target_path"])
        entries = self._list_entries(repo, snapshot_id, subpath)
        selected = [e for e in entries if self._matches(e.path, include, exclude)]
        needed = sum(e.size for e in selected)
        space = self._check_target(target, repo=repo, needed=needed)
        conflicts: list[dict[str, Any]] = []
        for entry in selected:
            candidate = target / entry.path.lstrip("/")
            if candidate.exists() or candidate.is_symlink():
                conflicts.append({"path": str(candidate), "type": entry.type, "size": entry.size})
                if len(conflicts) >= 200:
                    break
        payload = self._normalise(
            repository_id=repository_id,
            snapshot_id=snapshot_id,
            target_path=target_path,
            overwrite=overwrite,
            subpath=subpath,
            include_patterns=include,
            exclude_patterns=exclude,
            delete=delete,
            verify=verify,
            sparse=sparse,
        )
        session = self.factory()
        try:
            operation = RestoreOperation(
                repository_id=repository_id,
                job_id=None,
                snapshot_id=snapshot_id,
                subpath=subpath,
                include_patterns=include,
                exclude_patterns=exclude,
                target_path=str(target),
                overwrite_mode=overwrite,
                delete_extraneous=delete,
                verify_after_restore=verify,
                conflicts_detected_count=len(conflicts),
                status="PREVIEWED",
            )
            session.add(operation)
            session.flush()
            payload["operation_id"] = operation.id
            token, token_row = issue_token(
                session,
                action_type="restore",
                payload=payload,
                ttl_seconds=self.settings.preview_token_ttl_seconds,
            )
            operation.preview_token_hash = token_row.token_hash
            operation.report = {
                "preview": {
                    "conflict_sample": conflicts[:MAX_CONFLICT_SAMPLE],
                    "conflict_count": len(conflicts),
                    "entries_matched": len(selected),
                    "bytes_required": needed,
                    "free_bytes": space.get("free_bytes"),
                    "target_exists": space.get("exists"),
                    "selection": {
                        "include_patterns": include,
                        "exclude_patterns": exclude,
                        "subpath": subpath,
                    },
                    "notes": [
                        "Conflict detection uses fnmatch against snapshot file paths and can differ "
                        "from restic's include matching for unusual globs.",
                        "A dry-run restore is not executed here; restic --dry-run and --verify are "
                        "mutually exclusive, so the preflight is computed from repository metadata.",
                    ],
                }
            }
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="restore.preview",
                resource_type="restore_operation",
                resource_id=operation.id,
                metadata={
                    "repository_id": repository_id,
                    "snapshot_id": snapshot_id,
                    "target": str(target),
                    "overwrite": overwrite,
                    "delete": delete,
                    "conflicts": len(conflicts),
                },
            )
            session.commit()
            return {
                "operation_id": operation.id,
                "preview_token": token,
                "expires_at": token_row.expires_at.isoformat(),
                "conflict_count": len(conflicts),
                "conflict_sample": conflicts[:MAX_CONFLICT_SAMPLE],
                "entries_matched": len(selected),
                "bytes_required": needed,
                "free_bytes": space.get("free_bytes"),
                "target_path": str(target),
                "overwrite": overwrite,
                "delete": delete,
                "needs_typed_confirmation": overwrite != "never" or delete,
                "warnings": _preview_warnings(space, needed, conflicts, overwrite, delete),
            }
        finally:
            session.close()

    # -- execute --------------------------------------------------------
    def execute(
        self,
        *,
        operation_id: str,
        preview_token: str,
        typed_target_path: str | None = None,
        actor: str = "api_token",
    ) -> RestoreOperation:
        session = self.factory()
        try:
            operation = session.get(RestoreOperation, operation_id)
            if operation is None:
                raise LookupError(f"restore operation {operation_id} not found")
            if operation.status != "PREVIEWED":
                raise RestoreError(f"restore operation is {operation.status}, not PREVIEWED")
            needs_typed = operation.overwrite_mode != "never" or operation.delete_extraneous
            if needs_typed and (not typed_target_path or typed_target_path != operation.target_path):
                raise RestoreError(
                    "typed confirmation required: pass the exact target path for "
                    "overwrite or delete operations"
                )
            payload = self._normalise(
                repository_id=operation.repository_id,
                snapshot_id=operation.snapshot_id,
                target_path=operation.target_path,
                overwrite=operation.overwrite_mode,
                subpath=operation.subpath,
                include_patterns=list(operation.include_patterns or []),
                exclude_patterns=list(operation.exclude_patterns or []),
                delete=bool(operation.delete_extraneous),
                verify=bool(operation.verify_after_restore),
                sparse=bool((operation.report or {}).get("preview", {}).get("sparse", True)),
                operation_id=operation.id,
            )
            if operation.preview_token_hash != hash_token(preview_token):
                raise RestoreError("preview token does not belong to this operation")
            try:
                consume_token(
                    session,
                    token=preview_token,
                    action_type="restore",
                    payload=payload,
                )
            except PreviewTokenError as exc:
                raise RestoreError(str(exc)) from exc
            repo = session.get(Repository, operation.repository_id)
            if repo is None:
                raise LookupError("repository not found")
            operation.status = "RUNNING"
            operation.started_at = utcnow()
            session.commit()
            repo_id = repo.id
        finally:
            session.close()

        lock = self.locks.repo_lock(repo_id, timeout=1.0, owner=f"restore:{operation_id}")
        try:
            try:
                lock.acquire()
            except LockBusy as exc:
                self._finish(operation_id, status="FAILED", error=str(exc))
                raise RestoreError(str(exc)) from exc
            repo = self._repo(repo_id)
            target = Path(operation.target_path)
            assert_safe_destination(target, repository_path=Path(repo.location))
            adapter = self.repositories.adapter_for(repo)
            try:
                result = adapter.restore(
                    snapshot_id=operation.snapshot_id,
                    target=str(target),
                    overwrite=operation.overwrite_mode,
                    subpath=operation.subpath,
                    include_patterns=list(operation.include_patterns or []),
                    exclude_patterns=list(operation.exclude_patterns or []),
                    delete=bool(operation.delete_extraneous),
                    verify=bool(operation.verify_after_restore),
                    sparse=bool((operation.report or {}).get("preview", {}).get("sparse", True)),
                    timeout=self.settings.restore_timeout_seconds,
                )
            except EngineError as exc:
                self._finish(operation_id, status="FAILED", error=str(exc))
                raise
            passed = result.outcome is Outcome.SUCCEEDED
            report = {
                **(((operation.report or {}).get("preview") and {"preview": operation.report["preview"]}) or {}),
                "execution": {
                    "restic_outcome": result.outcome.value,
                    "exit_code": result.exit_code,
                    "files_restored": result.files_restored,
                    "files_skipped": result.files_skipped,
                    "bytes_restored": result.bytes_restored,
                    "duration_seconds": result.duration_seconds,
                    "verify": bool(operation.verify_after_restore),
                },
                "verification": {"passed": passed, "method": "restic --verify during restore"},
            }
            self._finish(
                operation_id,
                status="SUCCEEDED" if passed else "FAILED",
                files_restored=result.files_restored,
                files_skipped=result.files_skipped,
                bytes_restored=result.bytes_restored,
                duration=result.duration_seconds,
                exit_code=result.exit_code,
                verification_passed=passed,
                report=report,
                error=None if passed else "restore failed",
            )
            self._audit(
                actor,
                "restore.execute",
                operation_id,
                "SUCCESS" if passed else "FAILURE",
                {
                    "snapshot_id": operation.snapshot_id,
                    "target": operation.target_path,
                    "files": result.files_restored,
                },
            )
            return self.get(operation_id)
        finally:
            lock.release()

    def _finish(
        self,
        operation_id: str,
        *,
        status: str,
        files_restored: int | None = None,
        files_skipped: int | None = None,
        bytes_restored: int | None = None,
        duration: float | None = None,
        exit_code: int | None = None,
        verification_passed: bool | None = None,
        report: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        session = self.factory()
        try:
            operation = session.get(RestoreOperation, operation_id)
            if operation is None:
                return
            operation.status = status
            operation.files_restored = files_restored
            operation.files_skipped = files_skipped
            operation.bytes_restored = bytes_restored
            operation.duration_seconds = duration
            operation.exit_code = exit_code
            operation.verification_passed = verification_passed
            operation.ended_at = utcnow()
            operation.error_message = error
            if report:
                operation.report = report
            session.commit()
        finally:
            session.close()

    # -- read -----------------------------------------------------------
    def get(self, operation_id: str) -> RestoreOperation:
        session = self.factory()
        try:
            operation = session.get(RestoreOperation, operation_id)
            if operation is None:
                raise LookupError(f"restore operation {operation_id} not found")
            return operation
        finally:
            session.close()

    def history(self, *, limit: int = 50, repository_id: str | None = None) -> list[RestoreOperation]:
        session = self.factory()
        try:
            stmt = select(RestoreOperation).order_by(RestoreOperation.started_at.desc().nullslast())
            if repository_id:
                stmt = stmt.where(RestoreOperation.repository_id == repository_id)
            return list(session.scalars(stmt.limit(limit)).all())
        finally:
            session.close()

    def report(self, operation_id: str) -> dict[str, Any]:
        operation = self.get(operation_id)
        return {
            "operation_id": operation.id,
            "repository_id": operation.repository_id,
            "snapshot_id": operation.snapshot_id,
            "target_path": operation.target_path,
            "overwrite_mode": operation.overwrite_mode,
            "status": operation.status,
            "started_at": operation.started_at.isoformat() if operation.started_at else None,
            "ended_at": operation.ended_at.isoformat() if operation.ended_at else None,
            "files_restored": operation.files_restored,
            "files_skipped": operation.files_skipped,
            "bytes_restored": operation.bytes_restored,
            "verification_passed": operation.verification_passed,
            "error_message": operation.error_message,
            "details": operation.report or {},
            "sha256_evidence": _target_manifest(Path(operation.target_path), limit=50)
            if operation.status == "SUCCEEDED"
            else [],
        }

    def _audit(self, actor: str, action: str, resource_id: str, outcome: str, metadata: dict[str, Any]) -> None:
        session = self.factory()
        try:
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action=action,
                resource_type="restore_operation",
                resource_id=resource_id,
                outcome=outcome,  # type: ignore[arg-type]
                metadata=metadata,
            )
            session.commit()
        finally:
            session.close()


def _preview_warnings(
    space: dict[str, Any],
    needed: int,
    conflicts: list[dict[str, Any]],
    overwrite: str,
    delete: bool,
) -> list[str]:
    warnings: list[str] = []
    free = space.get("free_bytes")
    if isinstance(free, int) and needed:
        pct = (needed / free) * 100 if free else 100
        if pct > 80:
            warnings.append(
                f"this restore needs {pct:.0f}% of the free space at the target"
            )
    if conflicts and overwrite == "never":
        warnings.append(
            f"{len(conflicts)} files already exist; with --overwrite never they will be skipped"
        )
    if conflicts and overwrite != "never":
        warnings.append(f"{len(conflicts)} existing files will be overwritten")
    if delete:
        warnings.append(
            "extraneous files in the restore scope will be deleted; verify include/exclude patterns"
        )
    if not space.get("exists"):
        warnings.append("the target directory does not exist yet and will be created")
    return warnings


def _target_manifest(target: Path, *, limit: int = 50) -> list[dict[str, Any]]:
    """SHA-256 evidence for files restored under the target."""
    evidence: list[dict[str, Any]] = []
    if not target.exists():
        return evidence
    for dirpath, _dirnames, filenames in os.walk(target):
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if not path.is_file() or path.is_symlink():
                continue
            digest = hashlib.sha256()
            try:
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(chunk)
                evidence.append(
                    {"path": str(path), "sha256": digest.hexdigest(), "size": path.stat().st_size}
                )
            except OSError:
                continue
            if len(evidence) >= limit:
                return evidence
    return evidence
