"""Application context shared by the CLI, API and background workers."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings, get_settings, prepare_runtime_dirs
from ironclad.db.session import init_database, make_session_factory
from ironclad.locking.locks import LockManager
from ironclad.security.auth import AuthManager


@dataclass
class AppContext:
    settings: Settings
    session_factory: sessionmaker[Session]
    auth: AuthManager
    locks: LockManager

    @property
    def log_dir(self) -> Path:
        return self.settings.log_dir

    def restic_bin(self) -> str:
        configured = self.settings.restic_bin
        candidate = Path(configured)
        if candidate.is_absolute() and candidate.exists():
            return str(candidate)
        if configured != "restic":
            return configured
        local = Path.cwd() / ".tools" / "restic"
        if local.exists():
            return str(local)
        import shutil

        found = shutil.which("restic")
        return found or "restic"


def build_context(settings: Settings | None = None, *, migrate: bool = True) -> AppContext:
    settings = settings or get_settings()
    prepare_runtime_dirs(settings)
    engine = init_database(settings.effective_database_url)
    factory = make_session_factory(engine)
    if migrate:
        from ironclad.db.startup import reconcile_orphans

        reconcile_orphans(factory)
    return AppContext(
        settings=settings,
        session_factory=factory,
        auth=AuthManager(settings),
        locks=LockManager(settings.lock_dir),
    )


@lru_cache(maxsize=1)
def get_context() -> AppContext:
    return build_context()


def reset_context() -> None:
    get_context.cache_clear()
