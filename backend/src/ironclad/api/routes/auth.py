"""Session authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from ironclad.api.deps import (
    Principal,
    clear_session_cookie,
    get_services,
    require_auth,
    set_session_cookie,
)
from ironclad.api.errors import ApiError
from ironclad.api.schemas import SessionRequest
from ironclad.security.auth import COOKIE_NAME

router = APIRouter(tags=["auth"])


@router.post("/auth/session")
def create_session(
    payload: SessionRequest, request: Request, response: Response
) -> dict[str, object]:
    services = get_services(request)
    auth = services.context.auth
    client = request.client.host if request.client else "unknown"
    try:
        auth.check_rate_limit(client)
    except Exception as exc:
        raise ApiError(429, "RATE_LIMITED", str(exc)) from exc
    if not auth.verify_bootstrap_token(payload.token):
        auth.record_failure(client)
        raise ApiError(
            401,
            "UNAUTHORIZED",
            "Invalid bootstrap token",
            hint="Read the token from the IRONCLAD config directory (mode 0600).",
        )
    auth.reset_failures(client)
    session = auth.issue_session()
    secure = request.url.scheme == "https"
    set_session_cookie(response, session.token, secure=secure, ttl=services.context.settings.session_ttl_seconds)
    response.set_cookie(
        "ironclad_csrf",
        session.csrf,
        max_age=services.context.settings.session_ttl_seconds,
        httponly=False,
        samesite="strict",
        secure=secure,
        path="/",
    )
    return {
        "authenticated": True,
        "csrf_token": session.csrf,
        "expires_at": session.expires_at,
        "actor": "api_token",
    }


@router.get("/auth/me")
def me(request: Request) -> dict[str, object]:
    principal = require_auth(request)
    token = request.cookies.get(COOKIE_NAME)
    services = get_services(request)
    session = services.context.auth.verify_session(token) if token else None
    return {
        "authenticated": True,
        "actor": principal.actor,
        "via": principal.via,
        "csrf_token": session.csrf if session else None,
        "expires_at": session.expires_at if session else None,
        "auth_required": True,
    }


@router.delete("/auth/session")
def delete_session(request: Request, response: Response, _: Principal = Depends(require_auth)) -> dict[str, bool]:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        get_services(request).context.auth.revoke(token)
    clear_session_cookie(response)
    return {"authenticated": False}
