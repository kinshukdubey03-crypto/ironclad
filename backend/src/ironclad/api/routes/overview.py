"""Overview aggregation route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ironclad.api.deps import get_services, require_auth

router = APIRouter(tags=["overview"], dependencies=[Depends(require_auth)])


@router.get("/overview")
def overview(request: Request) -> dict[str, object]:
    return get_services(request).overview.build()
