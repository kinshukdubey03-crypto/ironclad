"""Repository records, credential binding and live probing."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import Repository, utcnow
from ironclad.engines.backends import backend_matrix, get_backend
from ironclad.engines.base import Capabilities, EngineError, Outcome
from ironclad.engines.restic.adapter import ResticAdapter
from ironclad.engines.restic.capabilities import probe_capabilities
from ironclad.security.paths import PathValidationError
from ironclad.security.secrets import CredentialError, mask, redactor, resolve_credential, validate_password_file
from ironclad.services import audit

_CAP_CACHE: dict[tuple[str, float], Capabilities] = {}


class RepositoryService:
    def __init__(self, factory: sessionmaker[Session], settings: Settings) -> None:
        self.factory = factory
        self.settings = settings

    # -- capabilities & adapter -----------------------------------------
    def capabilities(self) -> Capabilities:
        restic_bin = _restic_path(self.settings)
        try:
            mtime = os.stat(restic_bin).st_mtime
        except OSError:
            mtime = 0.0
        key = (restic_bin, mtime)
        if key not in _CAP_CACHE:
            _CAP_CACHE[key] = probe_capabilities(restic_bin)
        return _CAP_CACHE[key]

    def adapter_for(self, repo: Repository) -> ResticAdapter:
        password, _description = resolve_credential(repo.credential_type, repo.credential_ref)
        return ResticAdapter(
            _restic_path(self.settings),
            repo.location,
            password,
            capabilities=self.capabilities(),
            progress_fps=self.settings.restic_progress_fps,
            cache_dir=self.settings.data_dir / "cache",
            scratch_dir=self.settings.scratch_dir,
        )

    # -- CRUD -----------------------------------------------------------
    def list_all(self) -> list[Repository]:
        session = self.factory()
        try:
            return list(session.scalars(select(Repository).order_by(Repository.name)).all())
        finally:
            session.close()

    def get(self, repo_id: str) -> Repository:
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            return repo
        finally:
            session.close()

    def create(
        self,
        *,
        name: str,
        location: str,
        credential_type: str,
        credential_ref: str,
        sentinel_required: bool = False,
        initialize: bool = True,
        actor: str = "system",
    ) -> Repository:
        name = name.strip()
        if not name or len(name) > 128:
            raise ValueError("repository name must be 1-128 characters")
        if credential_type == "password_command":
            raise CredentialError(
                "password_command credentials cannot be set through IRONCLAD",
                hint="Use a mode 0600 password file or an environment variable instead.",
            )
        if credential_type not in {"password_file", "env_var"}:
            raise ValueError("credential_type must be password_file or env_var")
        path = Path(location).expanduser()
        if not path.is_absolute():
            raise PathValidationError("repository location must be an absolute path")
        if credential_type == "password_file":
            validate_password_file(Path(credential_ref))
        else:
            resolve_credential("env_var", credential_ref)
        sentinel_missing = sentinel_required and not (path / ".ironclad-repo-sentinel").exists()
        # A sentinel can be created together with a new repository.
        if sentinel_missing and path.exists() and any(path.iterdir()):
            raise ValueError("sentinel_required is set but .ironclad-repo-sentinel is missing")

        session = self.factory()
        try:
            repo = Repository(
                name=name,
                backend_type="local",
                location=str(path),
                sentinel_required=sentinel_required,
                credential_type=credential_type,
                credential_ref=credential_ref,
                availability_state="UNKNOWN",
            )
            session.add(repo)
            try:
                session.flush()
            except IntegrityError as exc:
                session.rollback()
                raise ValueError(f"repository name {name!r} already exists") from exc
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="repository.create",
                resource_type="repository",
                resource_id=repo.id,
                metadata={"name": name, "location": str(path), "credential": mask(credential_ref)},
            )
            session.commit()
        finally:
            session.close()

        if not initialize:
            return self.get(repo.id)
        return self.init(repo.id, actor=actor)

    def update(self, repo_id: str, changes: dict[str, Any], *, actor: str = "system") -> Repository:
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            if changes.get("credential_type") == "password_command":
                raise CredentialError("password_command credentials are not supported in v1.0.0")
            cred_type = changes.get("credential_type", repo.credential_type)
            cred_ref = changes.get("credential_ref", repo.credential_ref)
            if cred_type == "password_file":
                validate_password_file(Path(cred_ref))
            else:
                resolve_credential("env_var", cred_ref)
            if changes.get("name"):
                name = str(changes["name"]).strip()
                if not name or len(name) > 128:
                    raise ValueError("repository name must be 1-128 characters")
                repo.name = name
            repo.credential_type = cred_type
            repo.credential_ref = cred_ref
            if "sentinel_required" in changes and changes["sentinel_required"] is not None:
                repo.sentinel_required = bool(changes["sentinel_required"])
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="repository.update",
                resource_type="repository",
                resource_id=repo.id,
                metadata={"fields": sorted(changes.keys())},
            )
            session.commit()
            return repo
        finally:
            session.close()

    def init(self, repo_id: str, *, actor: str = "system") -> Repository:
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            adapter = self.adapter_for(repo)
            path = Path(repo.location)
            path.mkdir(parents=True, exist_ok=True, mode=0o700)
            existed = any(path.iterdir())
            try:
                if not existed:
                    adapter.init_repository()
                else:
                    adapter.cat_config()
                if repo.sentinel_required:
                    sentinel = path / ".ironclad-repo-sentinel"
                    if not sentinel.exists():
                        sentinel.write_text(
                            f"IRONCLAD repository sentinel for {repo.name}\n", encoding="utf-8"
                        )
                config = adapter.cat_config()
                repo.restic_repo_id = str(config.get("id", ""))[:128]
                repo.is_initialized = True
                repo.availability_state = "AVAILABLE"
                repo.last_probe_at = utcnow()
                repo.last_error_code = None
                repo.last_error_message = None
                audit.record(
                    session,
                    actor=actor,  # type: ignore[arg-type]
                    action="repository.init",
                    resource_type="repository",
                    resource_id=repo.id,
                    metadata={"created": not existed},
                )
                session.commit()
            except EngineError as exc:
                repo.availability_state = _state_for(exc)
                repo.last_error_code = exc.code
                repo.last_error_message = redactor.redact(str(exc))[:2000]
                repo.last_probe_at = utcnow()
                audit.record(
                    session,
                    actor=actor,  # type: ignore[arg-type]
                    action="repository.init",
                    resource_type="repository",
                    resource_id=repo.id,
                    outcome="FAILURE",
                    metadata={"code": exc.code},
                )
                session.commit()
                raise
            return repo
        finally:
            session.close()

    def probe(self, repo_id: str, *, actor: str = "system") -> Repository:
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            backend = get_backend("local", repo.location, sentinel_required=repo.sentinel_required)
            probe = backend.probe()
            repo.last_probe_at = utcnow()
            if not probe.available:
                repo.availability_state = "OFFLINE" if probe.exists else "MISSING"
                repo.last_error_code = "BACKEND_UNAVAILABLE"
                repo.last_error_message = probe.detail[:2000]
                session.commit()
                return repo
            adapter = self.adapter_for(repo)
            try:
                config = adapter.cat_config()
                repo.is_initialized = True
                repo.restic_repo_id = str(config.get("id", ""))[:128]
                snapshots = adapter.snapshots()
                if snapshots.outcome is Outcome.REPOSITORY_NOT_FOUND:
                    raise EngineError("repository config is missing", code="REPOSITORY_NOT_FOUND")
                if snapshots.outcome is Outcome.INVALID_CREDENTIALS:
                    repo.availability_state = "AUTH_FAILED"
                    raise EngineError("repository password rejected", code="INVALID_CREDENTIALS")
                repo.snapshot_count = len(snapshots.snapshots)
                stats = adapter.stats([snap.id for snap in snapshots.snapshots][:50])
                repo.total_bytes = stats.total_size
                repo.compression_ratio = stats.compression_ratio
                _fill_statvfs(repo, Path(repo.location))
                repo.availability_state = "AVAILABLE"
                repo.last_error_code = None
                repo.last_error_message = None
                audit.record(
                    session,
                    actor=actor,  # type: ignore[arg-type]
                    action="repository.probe",
                    resource_type="repository",
                    resource_id=repo.id,
                    metadata={"snapshots": repo.snapshot_count, "state": "AVAILABLE"},
                )
                session.commit()
                return repo
            except EngineError as exc:
                repo.availability_state = _state_for(exc)
                repo.last_error_code = exc.code
                repo.last_error_message = redactor.redact(str(exc))[:2000]
                session.commit()
                raise
        finally:
            session.close()

    def locks(self, repo_id: str) -> list[dict[str, Any]]:
        repo = self.get(repo_id)
        adapter = self.adapter_for(repo)
        return [
            {
                "id": lock.id,
                "time": lock.time,
                "hostname": lock.hostname,
                "username": lock.username,
                "pid": lock.pid,
            }
            for lock in adapter.locks()
        ]

    def unlock(self, repo_id: str, *, confirm: bool = False, remove_all: bool = False, actor: str = "system") -> None:
        if not confirm:
            raise ValueError("unlock requires explicit confirmation")
        repo = self.get(repo_id)
        adapter = self.adapter_for(repo)
        adapter.unlock(remove_all=remove_all)
        session = self.factory()
        try:
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="repository.unlock",
                resource_type="repository",
                resource_id=repo_id,
                metadata={"remove_all": remove_all},
            )
            session.commit()
        finally:
            session.close()

    def delete(self, repo_id: str, *, confirm: bool = False, actor: str = "system") -> None:
        """Remove the IRONCLAD record only. Repository data is never deleted."""
        if not confirm:
            raise ValueError("deleting a repository record requires confirmation")
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            from ironclad.db.models import BackupJob

            jobs = session.scalars(select(BackupJob).where(BackupJob.repository_id == repo_id)).all()
            if jobs:
                raise ValueError(
                    "repository still has backup jobs; delete or move those jobs first"
                )
            session.delete(repo)
            audit.record(
                session,
                actor=actor,  # type: ignore[arg-type]
                action="repository.delete_record",
                resource_type="repository",
                resource_id=repo_id,
                metadata={"data_deleted": False, "location": repo.location},
            )
            session.commit()
        finally:
            session.close()

    @staticmethod
    def matrix() -> list[dict[str, object]]:
        return backend_matrix()


def _restic_path(settings: Settings) -> str:
    configured = settings.restic_bin
    candidate = Path(configured)
    if candidate.is_absolute() and candidate.exists():
        return str(candidate)
    local = Path.cwd() / ".tools" / "restic"
    if configured == "restic" and local.exists():
        return str(local)
    return configured


def _state_for(exc: EngineError) -> str:
    mapping = {
        "REPOSITORY_NOT_FOUND": "MISSING",
        "REPOSITORY_LOCKED": "LOCKED",
        "INVALID_CREDENTIALS": "AUTH_FAILED",
        "RESTIC_UNUSABLE": "UNKNOWN",
    }
    return mapping.get(exc.code, "CORRUPTED" if "corrupt" in str(exc).lower() else "UNKNOWN")


def _fill_statvfs(repo: Repository, path: Path) -> None:
    try:
        stat = os.statvfs(path)
    except OSError:
        return
    repo.total_bytes = stat.f_blocks * stat.f_frsize
    repo.free_bytes = stat.f_bavail * stat.f_frsize
    repo.used_bytes = repo.total_bytes - repo.free_bytes
    repo.inodes_total = stat.f_files
    repo.inodes_free = stat.f_favail
