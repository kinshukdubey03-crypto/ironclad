"""Auth, CSRF, request identity and pagination dependencies."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from fastapi import Request, Response

from ironclad.api.errors import ApiError
from ironclad.security.auth import (
    COOKIE_NAME,
    CSRF_HEADER,
    AuthError,
    bearer_from_header,
    require_origin,
)
from ironclad.services.registry import Services


def get_services(request: Request) -> Services:
    services: Services | None = getattr(request.app.state, "services", None)
    if services is None:  # pragma: no cover - app factory always sets this
        raise ApiError(503, "NOT_READY", "Services are not initialised")
    return services


def request_id_for(request: Request) -> str:
    existing = getattr(request.state, "request_id", None)
    if existing:
        return str(existing)
    incoming = request.headers.get("X-Request-ID")
    request_id = incoming[:64] if incoming and incoming.isascii() else str(uuid.uuid4())
    request.state.request_id = request_id
    return request_id


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@dataclass
class Principal:
    actor: str
    via: str
    session_csrf: str | None = None


def authenticate(request: Request) -> Principal:
    services = get_services(request)
    auth = services.context.auth
    request_id_for(request)
    client = client_key(request)
    try:
        auth.check_rate_limit(client)
    except AuthError as exc:
        raise ApiError(429, "RATE_LIMITED", str(exc)) from exc

    bearer = bearer_from_header(request.headers.get("Authorization"))
    cookie = request.cookies.get(COOKIE_NAME)

    if bearer:
        if auth.verify_bootstrap_token(bearer):
            return Principal(actor="api_token", via="bearer")
        session = auth.verify_session(bearer)
        if session is not None:
            return Principal(actor="api_token", via="bearer_session", session_csrf=session.csrf)
        auth.record_failure(client)
        raise ApiError(401, "UNAUTHORIZED", "Invalid or expired token")

    if cookie:
        session = auth.verify_session(cookie)
        if session is None:
            auth.record_failure(client)
            raise ApiError(401, "UNAUTHORIZED", "Session is invalid or expired")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            provided = request.headers.get(CSRF_HEADER)
            if not auth.verify_csrf(cookie, provided):
                raise ApiError(403, "CSRF_REJECTED", "Missing or invalid CSRF token")
            origin = request.headers.get("Origin") or request.headers.get("Referer")
            if not require_origin(origin, request.headers.get("Host")):
                raise ApiError(403, "ORIGIN_REJECTED", "Cross-origin request rejected")
        auth.reset_failures(client)
        return Principal(actor="api_token", via="cookie", session_csrf=session.csrf)

    auth.record_failure(client)
    raise ApiError(401, "UNAUTHORIZED", "Authentication required")


def require_auth(request: Request) -> Principal:
    """FastAPI dependency: authenticate every /api/v1 route."""
    return authenticate(request)


def set_session_cookie(response: Response, token: str, *, secure: bool, ttl: int) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=ttl,
        httponly=True,
        samesite="strict",
        secure=secure,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/")


@dataclass
class Pagination:
    limit: int
    offset: int


def pagination(limit: int = 50, offset: int = 0) -> Pagination:
    if limit < 1 or limit > 500:
        raise ApiError(422, "VALIDATION_ERROR", "limit must be between 1 and 500")
    if offset < 0:
        raise ApiError(422, "VALIDATION_ERROR", "offset must be >= 0")
    return Pagination(limit=limit, offset=offset)


def now_ms() -> int:
    return int(time.time() * 1000)
