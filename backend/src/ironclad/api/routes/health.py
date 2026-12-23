"""Health endpoints. Liveness is the only unauthenticated route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ironclad.api.deps import Principal, get_services, require_auth

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health")
def health(request: Request, _: Principal = Depends(require_auth)) -> dict[str, object]:
    services = get_services(request)
    return services.health.evaluate()
