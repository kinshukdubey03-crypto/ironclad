"""Path, tag and snapshot validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from ironclad.security.paths import (
    PathValidationError,
    assert_safe_destination,
    canonicalize_within,
    is_blocked_destination,
    validate_absolute_target,
    validate_pattern,
    validate_snapshot_id,
    validate_source_path,
    validate_tag,
)


def test_source_path_must_exist_and_be_absolute(tmp_path: Path) -> None:
    with pytest.raises(PathValidationError):
        validate_source_path("relative/path")
    with pytest.raises(PathValidationError):
        validate_source_path(str(tmp_path / "missing"))
    assert validate_source_path(str(tmp_path)) == tmp_path.resolve()


def test_target_must_be_absolute(tmp_path: Path) -> None:
    with pytest.raises(PathValidationError):
        validate_absolute_target("not/absolute")
    assert validate_absolute_target(str(tmp_path / "new")) == (tmp_path / "new").resolve()


def test_blocked_destinations(tmp_path: Path) -> None:
    assert is_blocked_destination(Path("/")) is not None
    assert is_blocked_destination(Path("/etc")) is not None
    assert is_blocked_destination(Path("/boot")) is not None
    assert is_blocked_destination(Path("/usr/bin")) is not None
    assert is_blocked_destination(tmp_path) is None


def test_restore_inside_repository_is_blocked(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    with pytest.raises(PathValidationError):
        assert_safe_destination(repo / "restore", repository_path=repo)
    assert_safe_destination(tmp_path / "restore", repository_path=repo)


def test_snapshot_and_tag_validation() -> None:
    assert validate_snapshot_id("a" * 64) == "a" * 64
    assert validate_snapshot_id("latest", allow_latest=True) == "latest"
    with pytest.raises(PathValidationError):
        validate_snapshot_id("latest")
    with pytest.raises(PathValidationError):
        validate_snapshot_id("../../etc")
    assert validate_tag("ironclad-job:abc") == "ironclad-job:abc"
    with pytest.raises(PathValidationError):
        validate_tag("bad;tag")
    with pytest.raises(PathValidationError):
        validate_pattern("--exclude")


def test_canonicalize_within_rejects_escape(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    assert canonicalize_within(base, "sub/file") == base / "sub" / "file"
    with pytest.raises(PathValidationError):
        canonicalize_within(base, "../outside")
