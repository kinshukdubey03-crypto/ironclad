"""Repository flock behaviour."""

from __future__ import annotations

from pathlib import Path

import pytest

from ironclad.locking.locks import LockBusy, LockManager, age_seconds, lock_is_held


def test_lock_is_exclusive(tmp_path: Path) -> None:
    manager = LockManager(tmp_path)
    lock = manager.repo_lock("repo-1", timeout=0.1)
    with lock:
        assert lock_is_held(lock.path)
        with pytest.raises(LockBusy), manager.repo_lock("repo-1", timeout=0.1):
            pass
    assert not lock_is_held(lock.path)


def test_different_keys_do_not_block(tmp_path: Path) -> None:
    manager = LockManager(tmp_path)
    with manager.repo_lock("a"), manager.repo_lock("b"):
        pass


def test_age_seconds(tmp_path: Path) -> None:
    manager = LockManager(tmp_path)
    lock = manager.repo_lock("repo")
    with lock:
        age = age_seconds(lock.path)
        assert age is not None
        assert age >= 0
    assert age_seconds(tmp_path / "missing") is None


def test_lock_listing(tmp_path: Path) -> None:
    manager = LockManager(tmp_path)
    with manager.job_lock("job-1"):
        rows = manager.list_locks()
    assert any(row["file"] == "job-job-1.lock" for row in rows)
