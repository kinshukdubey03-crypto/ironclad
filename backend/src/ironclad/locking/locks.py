"""Cross-process advisory locks for CLI, API and systemd runs."""

from __future__ import annotations

import errno
import fcntl
import json
import os
import time
from pathlib import Path

from ironclad.config import ensure_private_dir
from ironclad.db.models import utcnow


class LockBusy(RuntimeError):
    """Another process holds the lock."""


class FileLock:
    """A blocking-with-timeout ``fcntl.flock`` lock that records its owner."""

    def __init__(
        self,
        path: Path,
        *,
        owner: str,
        timeout: float = 1.0,
        poll_interval: float = 0.1,
    ) -> None:
        self.path = path
        self.owner = owner
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._fd: int | None = None

    def _write_metadata(self, state: str) -> None:
        payload = {
            "owner": self.owner,
            "pid": os.getpid(),
            "state": state,
            "since": utcnow().isoformat(),
        }
        try:
            os.ftruncate(self._fd, 0)  # type: ignore[arg-type]
            os.lseek(self._fd, 0, os.SEEK_SET)  # type: ignore[arg-type]
            os.write(self._fd, json.dumps(payload).encode("utf-8"))  # type: ignore[arg-type]
        except OSError:
            pass

    def acquire(self) -> None:
        ensure_private_dir(self.path.parent)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._fd = fd
                self._write_metadata("held")
                return
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN):
                    os.close(fd)
                    raise
                if time.monotonic() >= deadline:
                    os.close(fd)
                    holder = inspect_lock(self.path)
                    raise LockBusy(
                        f"lock {self.path.name} is held"
                        + (f" by {holder.get('owner')} (pid {holder.get('pid')})" if holder else "")
                    ) from exc
                time.sleep(self.poll_interval)

    def release(self) -> None:
        if self._fd is None:
            return
        self._write_metadata("released")
        try:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None

    def __enter__(self) -> FileLock:
        self.acquire()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.release()

    @property
    def held(self) -> bool:
        return self._fd is not None


def inspect_lock(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        raw = path.read_text(encoding="utf-8").strip()
        return json.loads(raw) if raw else {}
    except (OSError, ValueError):
        return {}


def lock_is_held(path: Path) -> bool:
    if not path.exists():
        return False
    fd = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    except OSError:
        return True
    finally:
        os.close(fd)


def age_seconds(path: Path) -> float | None:
    meta = inspect_lock(path)
    since = meta.get("since")
    if not isinstance(since, str):
        try:
            return max(0.0, time.time() - path.stat().st_mtime)
        except OSError:
            return None
    try:
        from datetime import datetime

        started = datetime.fromisoformat(since)
    except ValueError:
        return None
    return max(0.0, (utcnow() - started).total_seconds())


class LockManager:
    """Owns lock file naming. Repository locks are taken before job locks."""

    def __init__(self, lock_dir: Path) -> None:
        self.lock_dir = lock_dir

    def repo_lock(self, repo_id: str, *, timeout: float = 1.0, owner: str = "") -> FileLock:
        return FileLock(
            self.lock_dir / f"repo-{repo_id}.lock", owner=owner or f"pid:{os.getpid()}", timeout=timeout
        )

    def job_lock(self, job_id: str, *, timeout: float = 1.0, owner: str = "") -> FileLock:
        return FileLock(
            self.lock_dir / f"job-{job_id}.lock", owner=owner or f"pid:{os.getpid()}", timeout=timeout
        )

    def list_locks(self) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        if not self.lock_dir.exists():
            return out
        for path in sorted(self.lock_dir.glob("*.lock")):
            meta = inspect_lock(path)
            meta["file"] = path.name
            meta["held"] = lock_is_held(path)
            meta["age_seconds"] = age_seconds(path)
            out.append(meta)
        return out
