"""systemd schedule routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ironclad.api.deps import Principal, get_services, require_auth
from ironclad.api.schemas import ScheduleModeRequest

router = APIRouter(tags=["schedules"], dependencies=[Depends(require_auth)])


@router.get("/schedules")
def list_schedules(request: Request) -> list[dict[str, object]]:
    return get_services(request).schedules.list_all()


@router.get("/schedules/{job_id}/preview-units")
def preview_units(job_id: str, request: Request, mode: str = "user") -> dict[str, object]:
    return get_services(request).schedules.preview_units(job_id, mode=mode)


@router.post("/schedules/{job_id}/sync")
def sync_schedule(
    job_id: str,
    payload: ScheduleModeRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    return get_services(request).schedules.sync(job_id, mode=payload.mode, actor=actor.actor)


@router.post("/schedules/{job_id}/install")
def install_schedule(
    job_id: str,
    payload: ScheduleModeRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    return get_services(request).schedules.install(job_id, mode=payload.mode, actor=actor.actor)


@router.delete("/schedules/{job_id}")
def remove_schedule(
    job_id: str,
    request: Request,
    mode: str = "user",
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    return get_services(request).schedules.remove(job_id, mode=mode, actor=actor.actor)
