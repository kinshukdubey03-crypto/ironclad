"""Alembic baseline stamping.

Fresh databases are created from SQLAlchemy metadata, then stamped with the
Alembic head revision so later migrations apply cleanly. See ``alembic/``.
"""

from __future__ import annotations

from sqlalchemy import Engine, text

BASELINE_REVISION = "0001_initial"


def stamp_baseline(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS alembic_version ("
                "version_num VARCHAR(32) NOT NULL, "
                "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
            )
        )
        current = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        if not current:
            conn.execute(
                text("INSERT INTO alembic_version (version_num) VALUES (:rev)"),
                {"rev": BASELINE_REVISION},
            )


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as conn:
        try:
            row = conn.execute(text("SELECT version_num FROM alembic_version")).fetchone()
        except Exception:
            return None
    return str(row[0]) if row else None
