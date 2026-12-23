"""Shared fixtures. Every test gets isolated config, data and runtime dirs."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from ironclad.config import Settings, prepare_runtime_dirs
from ironclad.services.context import AppContext, build_context
from ironclad.services.registry import Services, build_services

REPO_ROOT = Path(__file__).resolve().parents[2]
RESTIC_CANDIDATES = [REPO_ROOT / ".tools" / "restic", Path(shutil.which("restic") or "")]


def restic_binary() -> str | None:
    for candidate in RESTIC_CANDIDATES:
        if candidate and candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    runtime_dir = tmp_path / "run"
    s = Settings(
        config_dir=config_dir,
        data_dir=data_dir,
        runtime_dir=runtime_dir,
    )
    prepare_runtime_dirs(s)
    return s


@pytest.fixture()
def context(settings: Settings) -> AppContext:
    return build_context(settings)


@pytest.fixture()
def services(context: AppContext) -> Services:
    return build_services(context)


@pytest.fixture()
def source_dir(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    (root / "nested").mkdir(parents=True)
    (root / "hello.txt").write_text("hello ironclad\n", encoding="utf-8")
    (root / "nested" / "data.bin").write_bytes(b"\x00\x01\x02" * 512)
    return root


@pytest.fixture()
def password_file(tmp_path: Path) -> Path:
    path = tmp_path / "restic-pass"
    path.write_text("correct-horse-battery-staple\n", encoding="utf-8")
    path.chmod(0o600)
    return path


@pytest.fixture()
def restic_bin() -> str:
    binary = restic_binary()
    if binary is None:
        pytest.skip("restic binary not available")
    return binary


def make_repository(
    services: Services,
    tmp_path: Path,
    password_file: Path,
    *,
    initialize: bool = True,
    name: str = "test-repo",
) -> Any:
    return services.repositories.create(
        name=name,
        location=str(tmp_path / "repository"),
        credential_type="password_file",
        credential_ref=str(password_file),
        initialize=initialize,
        actor="test",
    )


def make_job(services: Services, repository_id: str, source_dir: Path, *, name: str = "test-job") -> Any:
    return services.jobs.create(
        name=name,
        repository_id=repository_id,
        source_paths=[str(source_dir)],
        schedule_kind="manual",
        actor="test",
    )
