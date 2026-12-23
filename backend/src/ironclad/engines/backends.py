"""Repository backend registry. Only the local backend is implemented."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

SENTINEL_NAME = ".ironclad-repo-sentinel"


class BackendError(RuntimeError):
    pass


class RepositoryBackend(Protocol):
    type: str

    def describe(self) -> dict[str, object]: ...

    def probe(self) -> BackendProbe: ...


@dataclass
class BackendProbe:
    exists: bool
    is_directory: bool
    sentinel_present: bool | None
    mount_point: str | None
    available: bool
    detail: str = ""


class LocalBackend:
    type = "local"

    def __init__(self, location: str, *, sentinel_required: bool = False) -> None:
        self.location = location
        self.sentinel_required = sentinel_required

    @property
    def path(self) -> Path:
        return Path(self.location)

    def describe(self) -> dict[str, object]:
        return {
            "type": self.type,
            "location": self.location,
            "sentinel_required": self.sentinel_required,
            "implemented": True,
        }

    def probe(self) -> BackendProbe:
        path = self.path
        if not path.exists():
            return BackendProbe(False, False, None, None, False, "repository path does not exist")
        if not path.is_dir():
            return BackendProbe(True, False, None, None, False, "repository path is not a directory")
        sentinel = (path / SENTINEL_NAME).exists()
        mount = _mount_for(path)
        if self.sentinel_required and not sentinel:
            return BackendProbe(
                True, True, False, mount, False, "required sentinel file is missing"
            )
        writable = os.access(path, os.W_OK | os.X_OK)
        return BackendProbe(
            True,
            True,
            sentinel,
            mount,
            writable,
            "" if writable else "repository path is not writable",
        )


def _mount_for(path: Path) -> str | None:
    """Best-effort mount point detection by walking parents."""
    try:
        resolved = path.resolve()
    except OSError:
        return None
    current = resolved
    try:
        while current != current.parent:
            if os.path.ismount(current):
                return str(current)
            current = current.parent
        if os.path.ismount(current):
            return str(current)
    except OSError:
        return None
    return None


@dataclass(frozen=True)
class PlannedBackend:
    type: str
    label: str
    status: Literal["PLANNED_UNIMPLEMENTED"] = "PLANNED_UNIMPLEMENTED"
    detail: str = ""


PLANNED_BACKENDS: tuple[PlannedBackend, ...] = (
    PlannedBackend("sftp", "SFTP", detail="Not implemented in v1.0.0; read-only roadmap entry."),
    PlannedBackend("s3", "S3-compatible object storage", detail="Not implemented in v1.0.0."),
    PlannedBackend("rclone", "rclone remote", detail="Not implemented in v1.0.0."),
    PlannedBackend(
        "external_mount",
        "External/removable mount",
        detail="Detected through the local backend; no dedicated driver in v1.0.0.",
    ),
)


def get_backend(backend_type: str, location: str, *, sentinel_required: bool = False) -> LocalBackend:
    if backend_type != "local":
        raise BackendError(
            f"backend type {backend_type!r} is not implemented; only 'local' is supported"
        )
    return LocalBackend(location, sentinel_required=sentinel_required)


def backend_matrix() -> list[dict[str, object]]:
    entries: list[dict[str, object]] = [
        {"type": "local", "label": "Local filesystem", "status": "IMPLEMENTED", "detail": ""}
    ]
    entries.extend(
        {
            "type": backend.type,
            "label": backend.label,
            "status": backend.status,
            "detail": backend.detail,
        }
        for backend in PLANNED_BACKENDS
    )
    return entries
