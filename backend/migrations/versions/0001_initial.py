"""Baseline schema for IRONCLAD v1.0.0.

The runtime creates tables with ``Base.metadata.create_all`` on a fresh database
and then stamps this revision. This baseline exists so future releases can ship
real migrations. Upgrading an existing v1.0.0 database to this revision is a
no-op.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

from ironclad.db.models import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Baseline stamp: tables are created by the application on a fresh database.
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    # Dropping every table is destructive and deliberately not automated.
    pass
