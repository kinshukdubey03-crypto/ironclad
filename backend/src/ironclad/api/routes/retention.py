"""Retention preview, apply and history routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from ironclad.api.deps import Principal, get_services, require_auth
from ironclad.api.schemas import (
    RetentionApplyRequest,
    RetentionPreviewRequest,
    retention_out,
)

router = APIRouter(tags=["retention"], dependencies=[Depends(require_auth)])


@router.post("/retention/preview")
def preview_retention(
    payload: RetentionPreviewRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    return get_services(request).retention.preview(
        repo_id=payload.repository_id,
        job_id=payload.job_id,
        policy=payload.policy,
        prune=payload.prune,
        actor=actor.actor,
    )


@router.post("/retention/apply")
def apply_retention(
    payload: RetentionApplyRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    return get_services(request).retention.apply(
        repo_id=payload.repository_id,
        job_id=payload.job_id,
        policy=payload.policy,
        prune=payload.prune,
        preview_token=payload.preview_token,
        allow_zero_keep=payload.allow_zero_keep,
        confirm=payload.confirm,
        actor=actor.actor,
    )


@router.get("/retention/history")
def retention_history(
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    repository_id: str | None = None,
) -> list[dict[str, object]]:
    return [
        retention_out(op)
        for op in get_services(request).retention.history(repo_id=repository_id, limit=limit)
    ]
