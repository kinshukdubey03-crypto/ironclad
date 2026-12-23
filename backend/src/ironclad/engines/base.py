"""Normalised engine DTOs shared by every backend."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol


class Outcome(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    FAILED = "FAILED"
    REPOSITORY_NOT_FOUND = "REPOSITORY_NOT_FOUND"
    REPOSITORY_LOCKED = "REPOSITORY_LOCKED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    TIMED_OUT = "TIMED_OUT"


class EngineError(RuntimeError):
    def __init__(self, message: str, *, code: str = "ENGINE_ERROR", hint: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.hint = hint


class RepositoryNotFound(EngineError):
    def __init__(self, message: str = "repository does not exist") -> None:
        super().__init__(message, code="REPOSITORY_NOT_FOUND")


class RepositoryLocked(EngineError):
    def __init__(self, message: str = "repository is locked") -> None:
        super().__init__(
            message,
            code="REPOSITORY_LOCKED",
            hint="Inspect locks with `ironclad repos locks`; unlock only after confirming no run is active.",
        )


class InvalidCredentials(EngineError):
    def __init__(self, message: str = "repository password is not accepted") -> None:
        super().__init__(message, code="INVALID_CREDENTIALS", hint="Check the configured credential reference.")


@dataclass(frozen=True)
class ResticVersion:
    raw: str
    major: int
    minor: int
    patch: int

    @property
    def tuple(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.patch)

    def at_least(self, major: int, minor: int) -> bool:
        return (self.major, self.minor) >= (major, minor)


@dataclass(frozen=True)
class Capabilities:
    version: ResticVersion
    has_exit_code_10: bool
    has_prune_json: bool
    advisories: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version.raw,
            "version_tuple": list(self.version.tuple),
            "has_exit_code_10": self.has_exit_code_10,
            "has_prune_json": self.has_prune_json,
            "advisories": list(self.advisories),
        }


@dataclass
class BackupSummary:
    snapshot_id: str | None = None
    files_new: int = 0
    files_changed: int = 0
    files_unmodified: int = 0
    data_added_bytes: int = 0
    total_files_processed: int = 0
    total_bytes_processed: int = 0
    duration_seconds: float = 0.0
    outcome: Outcome = Outcome.SUCCEEDED
    exit_code: int = 0
    error_message: str = ""


@dataclass
class Snapshot:
    id: str
    short_id: str
    time: str
    hostname: str = ""
    paths: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    parent: str | None = None
    program_version: str = ""
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "short_id": self.short_id,
            "time": self.time,
            "hostname": self.hostname,
            "paths": self.paths,
            "tags": self.tags,
            "parent": self.parent,
            "program_version": self.program_version,
            "summary": self.summary,
        }


@dataclass
class LsEntry:
    path: str
    type: str
    size: int = 0
    mode: str = ""
    mtime: str = ""
    name: str = ""
    struct_type: str = "node"

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "name": self.name,
            "type": self.type,
            "size": self.size,
            "mode": self.mode,
            "mtime": self.mtime,
            "struct_type": self.struct_type,
        }


@dataclass
class SnapshotsResult:
    snapshots: list[Snapshot] = field(default_factory=list)
    outcome: Outcome = Outcome.SUCCEEDED
    error: str = ""


@dataclass
class CheckResult:
    outcome: Outcome
    exit_code: int
    errors: list[str] = field(default_factory=list)
    broken_packs: list[str] = field(default_factory=list)
    suggest_repair_index: bool = False
    duration_seconds: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class StatsResult:
    total_size: int | None = None
    total_file_count: int | None = None
    compression_ratio: float | None = None
    compression_progress: float | None = None
    compression_space_saving: float | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ForgetResult:
    outcome: Outcome
    exit_code: int
    kept: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class PruneResult:
    outcome: Outcome
    exit_code: int
    reclaimed_bytes: int | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class RestoreResult:
    outcome: Outcome
    exit_code: int
    files_restored: int = 0
    files_skipped: int = 0
    bytes_restored: int = 0
    duration_seconds: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class LockInfo:
    id: str
    time: str
    hostname: str = ""
    username: str = ""
    pid: int | None = None
    stale: bool | None = None


class BackupEngine(Protocol):
    def probe(self) -> Capabilities: ...
    def init_repository(self) -> None: ...
    def backup(self, paths: list[str], **kwargs: Any) -> BackupSummary: ...
    def snapshots(self, **kwargs: Any) -> list[Snapshot]: ...
    def ls(self, snapshot_id: str, path: str | None = None) -> list[LsEntry]: ...
    def check(self, **kwargs: Any) -> CheckResult: ...
    def stats(self, snapshot_ids: list[str] | None = None) -> StatsResult: ...
    def forget(self, policy: dict[str, Any], **kwargs: Any) -> ForgetResult: ...
    def prune(self) -> PruneResult: ...
    def restore(self, **kwargs: Any) -> RestoreResult: ...
    def locks(self) -> list[LockInfo]: ...
    def unlock(self) -> None: ...
