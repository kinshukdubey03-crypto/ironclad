"""Append-only redacted audit trail."""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import AuditEvent
from ironclad.security.secrets import redactor

Actor = Literal["api_token", "cli", "scheduler", "system"]
Outcome = Literal["SUCCESS", "FAILURE", "DENIED"]


def record(
    session: Session,
    *,
    actor: Actor,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    outcome: Outcome = "SUCCESS",
    request_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        request_id=request_id,
        metadata_redacted=redactor.redact_obj(metadata or {}),
    )
    session.add(event)
    session.flush()
    return event


class AuditService:
    def __init__(self, factory: sessionmaker[Session]) -> None:
        self.factory = factory

    def record(self, **kwargs: Any) -> str:
        session = self.factory()
        try:
            event = record(session, **kwargs)
            session.commit()
            return event.id
        finally:
            session.close()

    def list_events(
        self, *, limit: int = 100, offset: int = 0, action: str | None = None
    ) -> list[AuditEvent]:
        session = self.factory()
        try:
            stmt = select(AuditEvent).order_by(AuditEvent.created_at.desc())
            if action:
                stmt = stmt.where(AuditEvent.action == action)
            return list(session.scalars(stmt.offset(offset).limit(limit)).all())
        finally:
            session.close()
