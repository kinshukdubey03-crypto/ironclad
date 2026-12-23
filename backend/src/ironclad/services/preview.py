"""Single-use preview tokens for destructive or overwrite-prone actions."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy.orm import Session, sessionmaker

from ironclad.db.models import PreviewToken, utcnow
from ironclad.security.secrets import hash_token, redactor

ActionType = Literal["restore", "retention_apply", "unlock"]


class PreviewTokenError(RuntimeError):
    pass


def payload_digest(payload: dict[str, Any]) -> str:
    canonical = json.dumps(redactor.redact_obj(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def issue_token(
    session: Session,
    *,
    action_type: ActionType,
    payload: dict[str, Any],
    ttl_seconds: int,
) -> tuple[str, PreviewToken]:
    token = secrets.token_urlsafe(32)
    row = PreviewToken(
        token_hash=hash_token(token),
        action_type=action_type,
        payload_digest=payload_digest(payload),
        expires_at=utcnow() + timedelta(seconds=ttl_seconds),
    )
    session.add(row)
    session.flush()
    return token, row


def consume_token(
    session: Session,
    *,
    token: str,
    action_type: ActionType,
    payload: dict[str, Any],
) -> PreviewToken:
    row = session.get(PreviewToken, hash_token(token))
    if row is None:
        raise PreviewTokenError("preview token is not recognised")
    if row.action_type != action_type:
        raise PreviewTokenError("preview token was issued for a different action")
    if row.consumed_at is not None:
        raise PreviewTokenError("preview token has already been used")
    if row.expires_at < utcnow():
        raise PreviewTokenError("preview token has expired; generate a new preview")
    if row.payload_digest != payload_digest(payload):
        raise PreviewTokenError("preview token does not match these parameters")
    row.consumed_at = utcnow()
    session.flush()
    return row


def cleanup_expired(factory: sessionmaker[Session], *, older_than_hours: int = 48) -> int:
    from sqlalchemy import select

    session = factory()
    try:
        cutoff = utcnow() - timedelta(hours=older_than_hours)
        rows = session.scalars(select(PreviewToken).where(PreviewToken.created_at < cutoff)).all()
        for row in rows:
            session.delete(row)
        session.commit()
        return len(rows)
    finally:
        session.close()
