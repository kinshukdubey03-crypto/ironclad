"""Consistent API error envelope and exception handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ironclad.engines.base import EngineError
from ironclad.locking.locks import LockBusy
from ironclad.security.secrets import CredentialError, redactor

logger = logging.getLogger("ironclad.api")


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: Any = None,
        hint: str = "",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.hint = hint


def error_payload(
    request: Request,
    *,
    code: str,
    message: str,
    details: Any = None,
    hint: str = "",
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": redactor.redact(message),
            "details": redactor.redact_obj(details),
            "hint": redactor.redact(hint),
            "request_id": getattr(request.state, "request_id", None),
        }
    }


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                request, code=exc.code, message=exc.message, details=exc.details, hint=exc.hint
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": list(err.get("loc", [])), "msg": err.get("msg", ""), "type": err.get("type", "")}
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=error_payload(
                request,
                code="VALIDATION_ERROR",
                message="Request validation failed",
                details=errors,
                hint="Check field types and required values.",
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                request,
                code=f"HTTP_{exc.status_code}",
                message=str(exc.detail),
            ),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(EngineError)
    async def engine_error(request: Request, exc: EngineError) -> JSONResponse:
        mapping = {
            "REPOSITORY_NOT_FOUND": (404, "REPOSITORY_NOT_FOUND"),
            "REPOSITORY_LOCKED": (409, "REPOSITORY_LOCKED"),
            "INVALID_CREDENTIALS": (401, "INVALID_CREDENTIALS"),
            "VALIDATION": (422, "VALIDATION_ERROR"),
        }
        code_status, code = mapping.get(exc.code, (500, "ENGINE_ERROR"))
        return JSONResponse(
            status_code=code_status,
            content=error_payload(request, code=code, message=str(exc), hint=exc.hint),
        )

    @app.exception_handler(LockBusy)
    async def lock_busy(request: Request, exc: LockBusy) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=error_payload(
                request,
                code="LOCK_BUSY",
                message=str(exc),
                hint="Wait for the active run to finish.",
            ),
        )

    @app.exception_handler(CredentialError)
    async def credential_error(request: Request, exc: CredentialError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=error_payload(request, code="CREDENTIAL_ERROR", message=str(exc), hint=exc.hint),
        )

    @app.exception_handler(LookupError)
    async def not_found(request: Request, exc: LookupError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=error_payload(request, code="NOT_FOUND", message=str(exc)),
        )

    @app.exception_handler(ValueError)
    async def value_error(request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_payload(request, code="VALIDATION_ERROR", message=str(exc)),
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled API error")
        return JSONResponse(
            status_code=500,
            content=error_payload(
                request,
                code="INTERNAL_ERROR",
                message="An internal error occurred. See the server log with the request id.",
            ),
        )
