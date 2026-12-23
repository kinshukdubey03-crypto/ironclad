"""Health findings and in-app notification routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select

from ironclad.api.deps import Principal, get_services, require_auth
from ironclad.api.schemas import finding_out, notification_out
from ironclad.db.models import HealthFinding, utcnow
from ironclad.services import audit

router = APIRouter(tags=["findings"], dependencies=[Depends(require_auth)])


@router.get("/findings")
def list_findings(
    request: Request,
    status: str | None = None,
    severity: str | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[dict[str, object]]:
    services = get_services(request)
    session = services.context.session_factory()
    try:
        stmt = select(HealthFinding).order_by(HealthFinding.last_seen_at.desc()).limit(limit)
        if status:
            stmt = stmt.where(HealthFinding.status == status)
        if severity:
            stmt = stmt.where(HealthFinding.severity == severity)
        return [finding_out(row) for row in session.scalars(stmt).all()]
    finally:
        session.close()


@router.post("/findings/{finding_id}/ack")
def acknowledge_finding(
    finding_id: str, request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, object]:
    services = get_services(request)
    session = services.context.session_factory()
    try:
        finding = session.get(HealthFinding, finding_id)
        if finding is None:
            raise LookupError(f"finding {finding_id} not found")
        finding.status = "ACKNOWLEDGED"
        finding.acknowledged_at = utcnow()
        audit.record(
            session,
            actor=actor.actor,  # type: ignore[arg-type]
            action="finding.acknowledge",
            resource_type="health_finding",
            resource_id=finding.id,
        )
        session.commit()
        return finding_out(finding)
    finally:
        session.close()


@router.get("/notifications")
def list_notifications(
    request: Request,
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=500),
) -> list[dict[str, object]]:
    return [
        notification_out(n)
        for n in get_services(request).notifications.list_all(unread_only=unread_only, limit=limit)
    ]


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str, request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, object]:
    notification = get_services(request).notifications.mark_read(notification_id)
    return notification_out(notification)
