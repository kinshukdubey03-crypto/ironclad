"""Snapshot listing, detail and lazy tree browsing."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from ironclad.api.deps import get_services, require_auth

router = APIRouter(tags=["snapshots"], dependencies=[Depends(require_auth)])


@router.get("/snapshots")
def list_snapshots(
    request: Request,
    repository_id: str = Query(..., min_length=8),
    job_id: str | None = None,
    tag: list[str] | None = Query(default=None),
    limit: int = Query(200, ge=1, le=1000),
) -> list[dict[str, object]]:
    return get_services(request).snapshots.list_for_repo(
        repository_id, job_id=job_id, tags=tag or None, limit=limit
    )


@router.get("/snapshots/{snapshot_id}")
def get_snapshot(
    snapshot_id: str, request: Request, repository_id: str = Query(..., min_length=8)
) -> dict[str, object]:
    return get_services(request).snapshots.get(repository_id, snapshot_id)


@router.get("/snapshots/{snapshot_id}/ls")
def browse_snapshot(
    snapshot_id: str,
    request: Request,
    repository_id: str = Query(..., min_length=8),
    path: str | None = None,
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> dict[str, object]:
    return get_services(request).snapshots.browse(
        repository_id, snapshot_id, path=path, limit=limit, offset=offset
    )
