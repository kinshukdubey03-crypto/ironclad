"""Path canonicalisation, injection guards and restore destination rules."""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path, PurePosixPath

SNAPSHOT_ID_RE = re.compile(r"^[0-9a-f]{8,64}$")
HOSTNAME_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
JOB_TAG_PREFIX = "ironclad-job:"

BLOCKED_RESTORE_ROOTS: tuple[str, ...] = (
    "/",
    "/bin",
    "/sbin",
    "/usr",
    "/lib",
    "/lib64",
    "/lib32",
    "/boot",
    "/dev",
    "/proc",
    "/sys",
    "/run",
    "/etc",
)

CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


class PathValidationError(ValueError):
    """A path, tag or identifier failed validation."""


def _reject_bad_text(value: str, *, field: str) -> None:
    if not isinstance(value, str) or value == "":
        raise PathValidationError(f"{field} must be a non-empty string")
    if "\x00" in value:
        raise PathValidationError(f"{field} contains a NUL byte")
    if CONTROL_CHARS.search(value):
        raise PathValidationError(f"{field} contains control characters")


def validate_source_path(raw: str, *, must_exist: bool = True) -> Path:
    """Validate an absolute backup source path."""
    _reject_bad_text(raw, field="source path")
    if raw.startswith("-"):
        raise PathValidationError("source path may not start with '-'")
    path = Path(raw)
    if not path.is_absolute():
        raise PathValidationError(f"source path must be absolute: {raw}")
    resolved = path.resolve()
    if resolved == Path("/"):
        raise PathValidationError("backing up '/' is not allowed; choose specific paths")
    if must_exist and not resolved.exists():
        raise PathValidationError(f"source path does not exist: {resolved}")
    return resolved


def validate_absolute_target(raw: str, *, must_exist: bool = False) -> Path:
    _reject_bad_text(raw, field="target path")
    if raw.startswith("-"):
        raise PathValidationError("target path may not start with '-'")
    path = Path(raw)
    if not path.is_absolute():
        raise PathValidationError(f"restore target must be absolute: {raw}")
    resolved = path.resolve()
    if resolved == Path("/"):
        raise PathValidationError("restore target may not be '/'")
    if must_exist and not resolved.exists():
        raise PathValidationError(f"restore target does not exist: {resolved}")
    return resolved


def is_blocked_destination(path: Path, *, repository_path: Path | None = None) -> str | None:
    resolved = path.resolve()
    for root in BLOCKED_RESTORE_ROOTS:
        root_path = Path(root)
        if resolved == root_path or root_path in resolved.parents:
            if root == "/":
                continue
            return f"{resolved} is inside protected system path {root}"
    if resolved == Path("/"):
        return "restore target may not be '/'"
    if repository_path is not None:
        repo = repository_path.resolve()
        if resolved == repo or repo in resolved.parents:
            return "restore target may not be inside the repository"
    return None


def assert_safe_destination(path: Path, *, repository_path: Path | None = None) -> Path:
    reason = is_blocked_destination(path, repository_path=repository_path)
    if reason:
        raise PathValidationError(reason)
    return path


def validate_snapshot_id(value: str, *, allow_latest: bool = False) -> str:
    _reject_bad_text(value, field="snapshot id")
    if allow_latest and value == "latest":
        return value
    if not SNAPSHOT_ID_RE.fullmatch(value):
        raise PathValidationError(
            "snapshot id must be 8-64 lowercase hexadecimal characters"
        )
    return value


def validate_tag(value: str) -> str:
    _reject_bad_text(value, field="tag")
    if value.startswith("-") or len(value) > 128:
        raise PathValidationError("tag is invalid")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/@ +-]{0,127}", value):
        raise PathValidationError(f"tag contains unsupported characters: {value!r}")
    return value


def validate_job_id(job_id: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", job_id):
        raise PathValidationError("invalid job id")
    return job_id


def validate_pattern(value: str, *, field: str = "pattern") -> str:
    _reject_bad_text(value, field=field)
    if value.startswith("-"):
        raise PathValidationError(f"{field} may not start with '-'")
    if len(value) > 4096:
        raise PathValidationError(f"{field} is too long")
    return value


def canonicalize_within(base: Path, relative: str) -> Path:
    """Join a snapshot-relative path to ``base`` and reject escapes."""
    _reject_bad_text(relative, field="relative path")
    if relative.startswith("-"):
        raise PathValidationError("relative path may not start with '-'")
    pure = PurePosixPath(relative.lstrip("/"))
    if any(part == ".." for part in pure.parts):
        raise PathValidationError("relative path may not contain '..'")
    candidate = (base / Path(*pure.parts)).resolve()
    base_resolved = base.resolve()
    if candidate != base_resolved and base_resolved not in candidate.parents:
        raise PathValidationError("resolved path escapes the allowed root")
    return candidate


def sanitize_slug(value: str, *, max_length: int = 40) -> str:
    """ASCII-only slug safe for systemd unit names and file names."""
    normalised = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", normalised).strip("-").lower()
    if not slug:
        slug = "job"
    return slug[:max_length].strip("-") or "job"


def is_probably_symlink(path: Path) -> bool:
    try:
        return path.is_symlink() or bool(os.path.islink(path))
    except OSError:
        return False
