"""Repository verification and restore drill routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from ironclad.api.deps import Principal, get_services, require_auth
from ironclad.api.schemas import RestoreTestCreate, VerificationCreate, drill_out, verification_out

router = APIRouter(tags=["verification"], dependencies=[Depends(require_auth)])


@router.get("/verifications")
def list_verifications(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, object]]:
    return [verification_out(v) for v in get_services(request).verification.list_checks(limit=limit)]


@router.post("/verifications", status_code=201)
def create_verification(
    payload: VerificationCreate, request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, object]:
    verification = get_services(request).verification.run_check(
        repo_id=payload.repository_id,
        mode=payload.mode,
        subset=payload.subset,
        job_id=payload.job_id,
        actor=actor.actor,
    )
    return verification_out(verification)


@router.get("/restore-tests")
def list_restore_tests(request: Request, limit: int = Query(50, ge=1, le=500)) -> list[dict[str, object]]:
    return [drill_out(t) for t in get_services(request).verification.list_drills(limit=limit)]


@router.post("/restore-tests", status_code=201)
def create_restore_test(
    payload: RestoreTestCreate, request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, object]:
    drill = get_services(request).verification.restore_drill(
        repo_id=payload.repository_id,
        snapshot_id=payload.snapshot_id,
        job_id=payload.job_id,
        canary_paths=payload.canary_paths or None,
        manifest=payload.manifest or None,
        comparison_mode=payload.comparison_mode,
        actor=actor.actor,
    )
    return drill_out(drill)
