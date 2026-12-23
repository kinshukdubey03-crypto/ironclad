"""Filesystem capacity, inode and mount/sentinel facts."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import Repository
from ironclad.engines.backends import LocalBackend


def statvfs_facts(path: Path) -> dict[str, Any]:
    try:
        stat = os.statvfs(path)
    except OSError as exc:
        return {"available": False, "error": str(exc)}
    total = stat.f_blocks * stat.f_frsize
    free = stat.f_bavail * stat.f_frsize
    inodes_total = stat.f_files
    inodes_free = stat.f_favail
    return {
        "available": True,
        "total_bytes": total,
        "used_bytes": max(0, total - free),
        "free_bytes": free,
        "free_pct": round((free / total) * 100, 2) if total else None,
        "inodes_total": inodes_total,
        "inodes_free": inodes_free,
        "inodes_free_pct": round((inodes_free / inodes_total) * 100, 2) if inodes_total else None,
    }


class StorageService:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.factory = factory

    def overview(self) -> list[dict[str, Any]]:
        session = self.factory()
        try:
            repos = list(session.query(Repository).all())
            return [self._for_repo(repo) for repo in repos]
        finally:
            session.close()

    def for_repo(self, repo_id: str) -> dict[str, Any]:
        session = self.factory()
        try:
            repo = session.get(Repository, repo_id)
            if repo is None:
                raise LookupError(f"repository {repo_id} not found")
            return self._for_repo(repo)
        finally:
            session.close()

    def _for_repo(self, repo: Repository) -> dict[str, Any]:
        path = Path(repo.location)
        backend = LocalBackend(repo.location, sentinel_required=repo.sentinel_required)
        probe = backend.probe()
        facts = statvfs_facts(path if path.exists() else path.parent)
        return {
            "repository_id": repo.id,
            "name": repo.name,
            "location": repo.location,
            "available": probe.available,
            "sentinel_present": probe.sentinel_present,
            "sentinel_required": repo.sentinel_required,
            "mount_point": probe.mount_point,
            "detail": probe.detail,
            "capacity": facts,
            "snapshot_count": repo.snapshot_count,
            "compression_ratio": repo.compression_ratio,
        }

    def scratch_free_bytes(self) -> int:
        directory = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
        return int(shutil.disk_usage(directory).free)


def human_bytes(value: int | None) -> str:
    if value is None:
        return "unknown"
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if size < 1024 or unit == "PiB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{value} B"
