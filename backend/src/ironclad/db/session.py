"""SQLite engine setup, schema creation and integrity checking."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import Base

_ENGINES: dict[str, Engine] = {}


class DatabaseCorrupted(RuntimeError):
    """SQLite reported corruption; IRONCLAD refuses to continue silently."""


def _apply_sqlite_pragmas(dbapi_connection: object, _record: object) -> None:
    cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
        cursor.execute("PRAGMA journal_mode = WAL")
        cursor.execute("PRAGMA busy_timeout = 5000")
        cursor.execute("PRAGMA synchronous = NORMAL")
    finally:
        cursor.close()


def sqlite_path_from_url(url: str) -> Path | None:
    prefix = "sqlite+pysqlite:///"
    if url.startswith(prefix):
        return Path(url[len(prefix) :])
    return None


def create_db_engine(url: str) -> Engine:
    engine = create_engine(
        url,
        future=True,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _apply_sqlite_pragmas)
    return engine


def get_engine(url: str) -> Engine:
    engine = _ENGINES.get(url)
    if engine is None:
        engine = create_db_engine(url)
        _ENGINES[url] = engine
    return engine


def reset_engines() -> None:
    for engine in _ENGINES.values():
        engine.dispose()
    _ENGINES.clear()


def harden_database_files(url: str) -> None:
    path = sqlite_path_from_url(url)
    if path is None:
        return
    for candidate in (path, Path(f"{path}-wal"), Path(f"{path}-shm")):
        if candidate.exists():
            os.chmod(candidate, stat.S_IRUSR | stat.S_IWUSR)


def check_integrity(engine: Engine) -> None:
    with engine.connect() as conn:
        rows = conn.execute(text("PRAGMA quick_check")).fetchall()
    problems = [row[0] for row in rows if row[0] != "ok"]
    if problems:
        raise DatabaseCorrupted(
            "SQLite integrity check failed: " + "; ".join(str(p) for p in problems)
        )


def ensure_schema(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    from ironclad.db.migrations import stamp_baseline

    stamp_baseline(engine)


def init_database(url: str) -> Engine:
    engine = get_engine(url)
    check_integrity(engine)
    ensure_schema(engine)
    harden_database_files(url)
    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
