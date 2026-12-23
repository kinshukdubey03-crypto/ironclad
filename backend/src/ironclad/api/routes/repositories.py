"""Repository management routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ironclad.api.deps import Principal, get_services, require_auth
from ironclad.api.schemas import (
    ConfirmRequest,
    RepositoryCreate,
    RepositoryUpdate,
    UnlockRequest,
    repository_out,
)

router = APIRouter(tags=["repositories"], dependencies=[Depends(require_auth)])


@router.get("/repositories")
def list_repositories(request: Request) -> list[dict[str, object]]:
    return [repository_out(repo) for repo in get_services(request).repositories.list_all()]


@router.post("/repositories", status_code=201)
def create_repository(
    payload: RepositoryCreate,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    repo = get_services(request).repositories.create(
        name=payload.name,
        location=payload.location,
        credential_type=payload.credential_type,
        credential_ref=payload.credential_ref,
        sentinel_required=payload.sentinel_required,
        initialize=payload.initialize,
        actor=actor.actor,
    )
    return repository_out(repo)


@router.get("/repositories/{repo_id}")
def get_repository(repo_id: str, request: Request) -> dict[str, object]:
    return repository_out(get_services(request).repositories.get(repo_id))


@router.patch("/repositories/{repo_id}")
def update_repository(
    repo_id: str,
    payload: RepositoryUpdate,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    changes = payload.model_dump(exclude_none=True)
    return repository_out(
        get_services(request).repositories.update(repo_id, changes, actor=actor.actor)
    )


@router.delete("/repositories/{repo_id}")
def delete_repository(
    repo_id: str,
    payload: ConfirmRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    get_services(request).repositories.delete(
        repo_id, confirm=payload.confirm, actor=actor.actor
    )
    return {"deleted": True, "repository_data_deleted": False}


@router.post("/repositories/{repo_id}/init")
def init_repository(repo_id: str, request: Request, actor: Principal = Depends(require_auth)) -> dict[str, object]:
    return repository_out(get_services(request).repositories.init(repo_id, actor=actor.actor))


@router.post("/repositories/{repo_id}/probe")
def probe_repository(repo_id: str, request: Request, actor: Principal = Depends(require_auth)) -> dict[str, object]:
    return repository_out(get_services(request).repositories.probe(repo_id, actor=actor.actor))


@router.get("/repositories/{repo_id}/locks")
def repository_locks(repo_id: str, request: Request) -> list[dict[str, object]]:
    return get_services(request).repositories.locks(repo_id)


@router.post("/repositories/{repo_id}/unlock")
def unlock_repository(
    repo_id: str,
    payload: UnlockRequest,
    request: Request,
    actor: Principal = Depends(require_auth),
) -> dict[str, object]:
    get_services(request).repositories.unlock(
        repo_id,
        confirm=payload.confirm,
        remove_all=payload.remove_all,
        actor=actor.actor,
    )
    return {"unlocked": True, "remove_all": payload.remove_all}


@router.get("/repositories/backends/matrix", include_in_schema=True)
def backend_matrix(_: Principal = Depends(require_auth)) -> list[dict[str, object]]:
    from ironclad.engines.backends import backend_matrix as matrix

    return matrix()
