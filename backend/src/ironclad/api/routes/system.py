"""System diagnostics, capabilities, storage, intelligence and settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select

from ironclad import __version__
from ironclad.api.deps import Principal, get_services, require_auth
from ironclad.api.schemas import SettingsPatch
from ironclad.db.models import Setting
from ironclad.services import audit

router = APIRouter(tags=["system"], dependencies=[Depends(require_auth)])

ALLOWED_SETTING_PREFIXES = ("ui.", "thresholds.", "defaults.")
SECRET_HINTS = ("password", "secret", "token", "key", "smtp_password")


@router.get("/system/doctor")
def doctor(request: Request) -> dict[str, object]:
    services = get_services(request)
    result = services.doctor.run()
    result["version"] = __version__
    return result


@router.get("/system/capabilities")
def capabilities(request: Request) -> dict[str, object]:
    services = get_services(request)
    caps = services.repositories.capabilities()
    return {
        "version": __version__,
        "restic": caps.to_dict(),
        "backends": services.repositories.matrix(),
        "smtp_enabled": services.context.settings.smtp_enabled,
        "bind": {
            "host": services.context.settings.host,
            "port": services.context.settings.port,
            "loopback_only": services.context.settings.is_loopback,
        },
    }


@router.get("/storage")
def storage(request: Request) -> list[dict[str, object]]:
    return get_services(request).storage.overview()


@router.get("/intelligence/rpo-rto")
def intelligence(request: Request) -> dict[str, object]:
    return get_services(request).intelligence.overview()


@router.get("/intelligence/rpo-rto/{job_id}")
def intelligence_for_job(job_id: str, request: Request) -> dict[str, object]:
    services = get_services(request)
    return {"rpo": services.intelligence.rpo(job_id), "rto": services.intelligence.rto(job_id)}


@router.get("/settings")
def get_settings_route(request: Request) -> dict[str, Any]:
    services = get_services(request)
    session = services.context.session_factory()
    try:
        stored = {
            row.key: row.value.get("value")
            for row in session.scalars(select(Setting)).all()
        }
    finally:
        session.close()
    settings = services.context.settings
    return {
        "stored": stored,
        "effective": {
            "host": settings.host,
            "port": settings.port,
            "restic_bin": settings.restic_bin,
            "progress_fps": settings.restic_progress_fps,
            "session_ttl_seconds": settings.session_ttl_seconds,
            "preview_token_ttl_seconds": settings.preview_token_ttl_seconds,
            "low_disk_warn_pct": settings.low_disk_warn_pct,
            "low_disk_crit_pct": settings.low_disk_crit_pct,
            "low_inode_warn_pct": settings.low_inode_warn_pct,
            "low_inode_crit_pct": settings.low_inode_crit_pct,
            "smtp_enabled": settings.smtp_enabled,
            "smtp_host": settings.smtp_host,
            "smtp_port": settings.smtp_port,
            "smtp_to_configured": bool(settings.smtp_to),
        },
        "editable_prefixes": list(ALLOWED_SETTING_PREFIXES),
        "secrets_note": (
            "SMTP passwords, restic passwords and tokens are read from the server "
            "environment or credential files only. They can never be set here."
        ),
    }


@router.patch("/settings")
def patch_settings(
    payload: SettingsPatch, request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, Any]:
    services = get_services(request)
    session = services.context.session_factory()
    try:
        for key, value in payload.values.items():
            lowered = key.lower()
            if any(hint in lowered for hint in SECRET_HINTS):
                raise ValueError(f"setting {key!r} looks secret and cannot be stored")
            if not key.startswith(ALLOWED_SETTING_PREFIXES):
                raise ValueError(
                    f"setting {key!r} is not editable; use one of {', '.join(ALLOWED_SETTING_PREFIXES)}"
                )
            row = session.get(Setting, key)
            if row is None:
                row = Setting(key=key, value={"value": value})
                session.add(row)
            else:
                row.value = {"value": value}
        audit.record(
            session,
            actor=actor.actor,  # type: ignore[arg-type]
            action="settings.update",
            resource_type="settings",
            resource_id=None,
            metadata={"keys": sorted(payload.values.keys())},
        )
        session.commit()
    finally:
        session.close()
    return get_settings_route(request)


@router.get("/audit")
def audit_events(
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    action: str | None = None,
) -> list[dict[str, object]]:
    from ironclad.api.schemas import audit_out

    return [
        audit_out(event)
        for event in get_services(request).audit.list_events(limit=limit, offset=offset, action=action)
    ]


@router.post("/reports/generate")
def generate_report(
    payload: dict[str, Any], request: Request, actor: Principal = Depends(require_auth)
) -> dict[str, object]:
    kind = str(payload.get("kind", "status"))
    fmt = str(payload.get("format", "json"))
    ref = payload.get("ref")
    report, content, path = get_services(request).reports.generate(
        kind, fmt, str(ref) if ref else None
    )
    services = get_services(request)
    session = services.context.session_factory()
    try:
        audit.record(
            session,
            actor=actor.actor,  # type: ignore[arg-type]
            action="report.generate",
            resource_type="report",
            resource_id=str(path) if path else kind,
            metadata={"kind": kind, "format": fmt},
        )
        session.commit()
    finally:
        session.close()
    return {
        "kind": kind,
        "format": fmt,
        "path": str(path) if path else None,
        "content": content,
        "report": report,
    }
