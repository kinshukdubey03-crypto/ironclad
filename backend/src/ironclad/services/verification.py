"""Repository integrity checks and isolated restore drills."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import BackupJob, Repository, RestoreTest, Verification, utcnow
from ironclad.engines.base import Outcome
from ironclad.locking.locks import LockBusy, LockManager
from ironclad.security.paths import PathValidationError, validate_snapshot_id
from ironclad.services import audit
from ironclad.services.repositories import RepositoryService

SUBSET_RE = re.compile(r"^(\d{1,4})/(\d{1,4})$")
MAX_HASH_BYTES = 8 * 1024 * 1024 * 1024


class VerificationError(RuntimeError):
    pass


def validate_subset(spec: str) -> str:
    match = SUBSET_RE.fullmatch(spec)
    if not match:
        raise PathValidationError("subset must look like 1/10")
    if int(match.group(1)) < 1 or int(match.group(1)) > int(match.group(2)):
        raise PathValidationError("subset numerator must be between 1 and the denominator")
    return spec


class VerificationService:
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

    # -- integrity check ------------------------------------------------
    def run_check(
        self,
        *,
        repo_id: str,
        mode: str = "metadata",
        subset: str | None = None,
        job_id: str | None = None,
        actor: str = "api_token",
    ) -> Verification:
        if mode not in {"metadata", "read_data_subset", "read_data_full"}:
            raise ValueError("mode must be metadata, read_data_subset or read_data_full")
        if mode == "read_data_subset":
            if not subset:
                raise ValueError("read_data_subset requires a subset such as 1/10")
            validate_subset(subset)
        elif subset:
            raise ValueError("subset is only valid for read_data_subset checks")
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            verification = Verification(
                repository_id=repo_id,
                job_id=job_id,
                mode=mode,
                subset_spec=subset,
                status="RUNNING",
                started_at=utcnow(),
            )
            session.add(verification)
            session.commit()
            verification_id = verification.id
        finally:
            session.close()

        lock = self.locks.repo_lock(repo_id, timeout=2.0, owner=f"verify:{verification_id}")
        try:
            try:
                lock.acquire()
            except LockBusy as exc:
                return self._finish_check(verification_id, outcome=None, error=str(exc))
            adapter = self.repositories.adapter_for(repo)
            result = adapter.check(
                read_data_subset=subset if mode == "read_data_subset" else None,
                read_data=mode == "read_data_full",
                timeout=self.settings.check_timeout_seconds,
            )
            verification = self._finish_check(
                verification_id,
                outcome=result.outcome,
                exit_code=result.exit_code,
                errors=result.errors,
                broken=result.broken_packs,
                suggest=result.suggest_repair_index,
                duration=result.duration_seconds,
                details=result.details,
                job_id=job_id,
                mode=mode,
            )
            status = "SUCCESS" if verification.status == "PASSED" else "FAILURE"
            self._audit(
                actor,
                "verification.check",
                verification_id,
                status,
                {"mode": mode, "subset": subset, "job_id": job_id, "errors": len(result.errors)},
            )
            return verification
        except Exception as exc:
            self._finish_check(verification_id, outcome=None, error=str(exc))
            self._audit(actor, "verification.check", verification_id, "FAILURE", {"error": str(exc)})
            raise
        finally:
            lock.release()

    def _finish_check(
        self,
        verification_id: str,
        *,
        outcome: Outcome | None,
        exit_code: int | None = None,
        errors: list[str] | None = None,
        broken: list[str] | None = None,
        suggest: bool = False,
        duration: float | None = None,
        details: dict[str, Any] | None = None,
        job_id: str | None = None,
        mode: str | None = None,
        error: str | None = None,
    ) -> Verification:
        session = self.factory()
        try:
            verification = session.get(Verification, verification_id)
            if verification is None:
                raise LookupError("verification disappeared")
            passed = outcome is Outcome.SUCCEEDED and not (errors or broken)
            verification.status = "PASSED" if passed else "FAILED"
            verification.exit_code = exit_code
            verification.errors_found_count = len(errors or [])
            verification.broken_packs = broken or []
            verification.suggest_repair_index = suggest
            verification.duration_seconds = duration
            verification.details = details or {}
            verification.ended_at = utcnow()
            verification.error_message = error
            if passed and job_id:
                job = session.get(BackupJob, job_id)
                if job is not None:
                    job.last_verification_id = verification.id
                    job.verification_state = (
                        "DATA_CHECKED" if mode in {"read_data_subset", "read_data_full"} else "STRUCTURE_CHECKED"
                    )
            elif not passed and job_id:
                job = session.get(BackupJob, job_id)
                if job is not None:
                    job.verification_state = "VERIFICATION_FAILED"
            session.commit()
            return verification
        finally:
            session.close()

    # -- restore drill --------------------------------------------------
    def restore_drill(
        self,
        *,
        repo_id: str,
        snapshot_id: str,
        job_id: str | None = None,
        canary_paths: list[str] | None = None,
        manifest: dict[str, str] | None = None,
        comparison_mode: str = "exact_manifest",
        actor: str = "api_token",
    ) -> RestoreTest:
        validate_snapshot_id(snapshot_id, allow_latest=True)
        if comparison_mode not in {"exact_manifest", "restic_verify_only", "source_comparison"}:
            raise ValueError("unsupported comparison mode")
        for path in canary_paths or []:
            if path.startswith("-") or ".." in path.split("/"):
                raise PathValidationError("invalid canary path")
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            test = RestoreTest(
                repository_id=repo_id,
                job_id=job_id,
                snapshot_id=snapshot_id,
                selection={"canary_paths": canary_paths or [], "manifest": manifest or {}},
                comparison_mode=comparison_mode,
                status="RUNNING",
                started_at=utcnow(),
            )
            session.add(test)
            session.commit()
            test_id = test.id
        finally:
            session.close()

        lock = self.locks.repo_lock(repo_id, timeout=2.0, owner=f"drill:{test_id}")
        temp_root: Path | None = None
        cleaned = True
        try:
            try:
                lock.acquire()
            except LockBusy as exc:
                return self._finish_drill(test_id, passed=False, error=str(exc), cleaned=False)
            repo = self.repositories.get(repo_id)
            adapter = self.repositories.adapter_for(repo)
            snapshots = adapter.snapshots()
            snapshot = next((s for s in snapshots.snapshots if s.id.startswith(snapshot_id[:8])), None)
            needed = int((snapshot.summary or {}).get("total_bytes_processed") or 0) if snapshot else 0
            scratch = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
            free = shutil.disk_usage(scratch).free
            if needed and free < int(needed * 1.10) + 64 * 1024 * 1024:
                return self._finish_drill(
                    test_id,
                    passed=False,
                    error=f"insufficient space for restore drill: need {needed} bytes, free {free}",
                    cleaned=False,
                )
            temp_root = Path(tempfile.mkdtemp(prefix="ironclad-drill-"))
            temp_root.chmod(0o700)
            include = canary_paths or None
            result = adapter.restore(
                snapshot_id=snapshot_id,
                target=str(temp_root),
                overwrite="never",
                include_patterns=include,
                verify=True,
                timeout=self.settings.restore_timeout_seconds,
            )
            findings: dict[str, Any] = {
                "restic_outcome": result.outcome.value,
                "restic_exit_code": result.exit_code,
                "canary_paths": canary_paths or [],
            }
            files_checked = 0
            mismatches: list[dict[str, str]] = []
            bytes_verified = 0
            if result.outcome is Outcome.SUCCEEDED:
                hashes = _hash_tree(temp_root)
                files_checked = len(hashes)
                bytes_verified = sum(size for _, size in hashes.values())
                if manifest:
                    for rel, expected in manifest.items():
                        actual = hashes.get(rel)
                        if actual is None:
                            mismatches.append({"path": rel, "reason": "missing after restore"})
                        elif actual[0] != expected:
                            mismatches.append(
                                {"path": rel, "reason": "sha256 mismatch", "expected": expected, "actual": actual[0]}
                            )
                findings["sample_hashes"] = {
                    rel: digest for rel, (digest, _size) in list(hashes.items())[:20]
                }
            passed = result.outcome is Outcome.SUCCEEDED and not mismatches
        finally:
            if temp_root is not None:
                try:
                    shutil.rmtree(temp_root, ignore_errors=False)
                    cleaned = not temp_root.exists()
                except OSError:
                    cleaned = False
            lock.release()

        self._finish_drill(
            test_id,
            passed=passed,
            files=files_checked,
            mismatches=mismatches,
            bytes_verified=bytes_verified,
            duration=result.duration_seconds,
            findings=findings,
            error=None if passed else "restore drill failed",
            cleaned=cleaned,
        )
        self._audit(
            actor,
            "verification.restore_drill",
            test_id,
            "SUCCESS" if passed else "FAILURE",
            {"snapshot_id": snapshot_id, "files_checked": files_checked, "mismatches": len(mismatches)},
        )
        session = self.factory()
        try:
            return session.get(RestoreTest, test_id)  # type: ignore[return-value]
        finally:
            session.close()

    def _finish_drill(
        self,
        test_id: str,
        *,
        passed: bool,
        files: int = 0,
        mismatches: list[dict[str, str]] | None = None,
        bytes_verified: int = 0,
        duration: float | None = None,
        findings: dict[str, Any] | None = None,
        error: str | None = None,
        cleaned: bool = True,
    ) -> RestoreTest:
        session = self.factory()
        try:
            test = session.get(RestoreTest, test_id)
            if test is None:
                raise LookupError("restore drill disappeared")
            test.status = "PASSED" if passed else "FAILED"
            test.files_checked = files
            test.mismatches_count = len(mismatches or [])
            test.bytes_verified = bytes_verified
            test.duration_seconds = duration
            test.findings = {**(findings or {}), "mismatches": mismatches or []}
            test.temp_dir_cleaned = cleaned
            test.ended_at = utcnow()
            if passed and test.job_id:
                job = session.get(BackupJob, test.job_id)
                if job is not None:
                    job.last_restore_drill_id = test.id
                    job.verification_state = "RESTORE_DRILL_PASSED"
            session.commit()
            return test
        finally:
            session.close()

    def list_checks(self, *, limit: int = 50) -> list[Verification]:
        session = self.factory()
        try:
            return list(
                session.scalars(
                    select(Verification).order_by(Verification.started_at.desc()).limit(limit)
                ).all()
            )
        finally:
            session.close()

    def list_drills(self, *, limit: int = 50) -> list[RestoreTest]:
        session = self.factory()
        try:
            return list(
                session.scalars(
                    select(RestoreTest).order_by(RestoreTest.started_at.desc()).limit(limit)
                ).all()
            )
        finally:
            session.close()

    def _audit(self, actor: str, action: str, resource_id: str, outcome: str, metadata: dict[str, Any]) -> None:
        session = self.factory()
        try:
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action=action,
                resource_type="verification",
                resource_id=resource_id,
                outcome=outcome,  # type: ignore[arg-type]
                metadata=metadata,
            )
            session.commit()
        finally:
            session.close()


def _hash_tree(root: Path, *, limit: int = 5000) -> dict[str, tuple[str, int]]:
    hashes: dict[str, tuple[str, int]] = {}
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in sorted(filenames):
            path = Path(dirpath) / name
            try:
                st = path.stat()
            except OSError:
                continue
            if not path.is_file() or st.st_size > MAX_HASH_BYTES:
                continue
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            rel = str(path.relative_to(root))
            hashes[rel] = (digest.hexdigest(), st.st_size)
            total += 1
            if total >= limit:
                return hashes
    return hashes
