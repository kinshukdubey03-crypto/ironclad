"""Backup job routes, run control and live SSE logs."""

from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from ironclad.api.deps import Principal, get_services, pagination, require_auth
from ironclad.api.schemas import ConfirmRequest, JobCreate, JobUpdate, RunRequest, job_out, run_out

router = APIRouter(tags=["jobs"], dependencies=[Depends(require_auth)])


@router.get("/jobs")
def list_jobs(request: Request) -> list[dict[str, object]]:
    return [job_out(job) for job in get_services(request).jobs.list_all()]


@router.post("/jobs", status_code=201)
def create_job(payload: JobCreate, request: Request, actor: Principal = Depends(require_auth)) -> dict[str, object]:
    job = get_services(request).jobs.create(**payload.model_dump(), actor=actor.actor)
    return job_out(job)


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request) -> dict[str, object]:
    return job_out(get_services(request).jobs.get(job_id))


@router.patch("/jobs/{job_id}")
def update_job(
    job_id: str,
    payload: JobUpdate,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    changes = payload.model_dump(exclude_none=True)
    return job_out(get_services(request).jobs.update(job_id, changes, actor=actor.actor))


@router.delete("/jobs/{job_id}")
def delete_job(
    job_id: str,
    payload: ConfirmRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    get_services(request).jobs.delete(job_id, confirm=payload.confirm, actor=actor.actor)
    return {"deleted": True, "history_deleted": True, "repository_data_deleted": False}


@router.post("/jobs/{job_id}/enable")
def enable_job(job_id: str, request: Request, actor: Principal = Depends(require_auth)) -> dict[str, object]:
    return job_out(get_services(request).jobs.set_enabled(job_id, True, actor=actor.actor))


@router.post("/jobs/{job_id}/disable")
def disable_job(job_id: str, request: Request, actor: Principal = Depends(require_auth)) -> dict[str, object]:
    return job_out(get_services(request).jobs.set_enabled(job_id, False, actor=actor.actor))


@router.post("/jobs/{job_id}/run", status_code=202)
def run_job(
    job_id: str,
    payload: RunRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    run = get_services(request).backups.start(job_id, trigger=payload.trigger, actor=actor.actor)
    return run_out(run)


@router.get("/jobs/{job_id}/runs")
def list_runs(
    job_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> list[dict[str, object]]:
    page = pagination(limit, offset)
    return [run_out(run) for run in get_services(request).jobs.runs(job_id, limit=page.limit, offset=page.offset)]


@router.get("/runs/{run_id}")
def get_run(run_id: str, request: Request) -> dict[str, object]:
    return run_out(get_services(request).backups.get_run(run_id))


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, request: Request, actor: Principal = Depends(require_auth)) -> dict[str, object]:
    return run_out(get_services(request).backups.cancel(run_id, actor=actor.actor))


@router.get("/runs/{run_id}/logs")
def run_logs(
    run_id: str, request: Request, limit: int = Query(200, ge=1, le=1000)
) -> list[dict[str, object]]:
    services = get_services(request)
    services.backups.get_run(run_id)
    return services.runlog.read(run_id, limit=limit)


@router.get("/runs/{run_id}/stream")
def stream_run(run_id: str, request: Request) -> StreamingResponse:
    services = get_services(request)

    def events() -> Iterator[str]:
        yield f"data: {json.dumps({'event': 'connected', 'run_id': run_id})}\n\n"
        for line in services.runlog.follow(run_id):
            yield f"data: {line}\n\n"
        run = services.backups.get_run(run_id)
        yield f"data: {json.dumps({'event': 'terminal', 'status': run.status})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
