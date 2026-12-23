"""Guided restore routes: preview, execute, history and report."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from ironclad.api.deps import Principal, get_services, require_auth
from ironclad.api.schemas import (
    RestoreExecuteRequest,
    RestorePreviewRequest,
    restore_out,
)

router = APIRouter(tags=["restores"], dependencies=[Depends(require_auth)])


@router.post("/restores/preview")
def preview_restore(
    payload: RestorePreviewRequest, request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, object]:
    return get_services(request).restores.preview(
        repository_id=payload.repository_id,
        snapshot_id=payload.snapshot_id,
        target_path=payload.target_path,
        overwrite=payload.overwrite,
        subpath=payload.subpath,
        include_patterns=payload.include_patterns,
        exclude_patterns=payload.exclude_patterns,
        delete=payload.delete,
        verify=payload.verify,
        sparse=payload.sparse,
        actor=actor.actor,
    )


@router.post("/restores/execute")
def execute_restore(
    payload: RestoreExecuteRequest, request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, object]:
    operation = get_services(request).restores.execute(
        operation_id=payload.operation_id,
        preview_token=payload.preview_token,
        typed_target_path=payload.typed_target_path,
        actor=actor.actor,
    )
    return restore_out(operation)


@router.get("/restores")
def list_restores(
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    repository_id: str | None = None,
) -> list[dict[str, object]]:
    return [
        restore_out(op)
        for op in get_services(request).restores.history(limit=limit, repository_id=repository_id)
    ]


@router.get("/restores/{operation_id}")
def get_restore(operation_id: str, request: Request) -> dict[str, object]:
    return restore_out(get_services(request).restores.get(operation_id))


@router.get("/restores/{operation_id}/report")
def restore_report(operation_id: str, request: Request, format: str = "json") -> dict[str, object]:
    services = get_services(request)
    if format == "json":
        return services.restores.report(operation_id)
    report, content, path = services.reports.generate("recovery", format, operation_id)
    return {"report": report, "content": content, "path": str(path) if path else None}
