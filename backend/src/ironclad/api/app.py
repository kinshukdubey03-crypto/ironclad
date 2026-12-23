"""FastAPI application factory with security middleware and SPA serving."""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ironclad import __version__
from ironclad.api.errors import install_error_handlers
from ironclad.api.routes import (
    audit,
    auth,
    findings,
    health,
    jobs,
    overview,
    repositories,
    restores,
    retention,
    schedules,
    snapshots,
    system,
    verifications,
)
from ironclad.config import Settings, get_settings, prepare_runtime_dirs
from ironclad.logging import setup_logging
from ironclad.services.registry import Services, build_services

logger = logging.getLogger("ironclad.api")

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)

ALLOWED_ORIGINS = [
    "http://127.0.0.1:8742",
    "http://localhost:8742",
]


def create_app(
    *,
    services: Services | None = None,
    settings: Settings | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    prepare_runtime_dirs(settings)
    setup_logging(settings.log_level)
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if application.state.services is None:
            application.state.services = build_services()
        application.state.started_at = time.time()
        yield

    app = FastAPI(
        lifespan=lifespan,
        title="IRONCLAD API",
        version=__version__,
        description=(
            "Linux backup and disaster recovery built on restic. "
            "A backup counts only when it has been verified and can be restored."
        ),
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.services = services

    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-IRC-CSRF", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def security_middleware(request: Request, call_next: Any) -> Any:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id[:64]
        content_length = request.headers.get("content-length")
        if content_length and content_length.isdigit() and int(content_length) > settings.max_request_bytes:
            return JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": f"request body exceeds {settings.max_request_bytes} bytes",
                        "details": None,
                        "hint": "",
                        "request_id": request.state.request_id,
                    }
                },
            )
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        return response

    install_error_handlers(app)

    api = "/api/v1"
    app.include_router(health.router, prefix=api)
    app.include_router(auth.router, prefix=api)
    app.include_router(overview.router, prefix=api)
    app.include_router(system.router, prefix=api)
    app.include_router(repositories.router, prefix=api)
    app.include_router(jobs.router, prefix=api)
    app.include_router(snapshots.router, prefix=api)
    app.include_router(verifications.router, prefix=api)
    app.include_router(restores.router, prefix=api)
    app.include_router(schedules.router, prefix=api)
    app.include_router(retention.router, prefix=api)
    app.include_router(findings.router, prefix=api)
    app.include_router(audit.router, prefix=api)

    dist = static_dir or _default_static_dir()
    if dist is not None and (dist / "index.html").exists():
        assets = dist / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str) -> Any:
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"error": {"code": "NOT_FOUND", "message": "Not found"}})
            candidate = (dist / full_path).resolve()
            if dist.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    return app


def _default_static_dir() -> Path | None:
    package_dir = Path(__file__).resolve().parent.parent
    candidates = [
        package_dir / "webui",
        Path.cwd() / "frontend" / "dist",
        Path(__file__).resolve().parent.parent.parent.parent / "frontend" / "dist",
    ]
    for candidate in candidates:
        if (candidate / "index.html").exists():
            return candidate
    return None

