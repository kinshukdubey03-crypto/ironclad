"""Pydantic request models and ORM serialisers."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from ironclad.db.models import (
    AuditEvent,
    BackupJob,
    HealthFinding,
    JobRun,
    Notification,
    Repository,
    RestoreOperation,
    RestoreTest,
    RetentionOperation,
    Verification,
)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# -- requests -----------------------------------------------------------
class SessionRequest(BaseModel):
    token: str = Field(min_length=8, max_length=512)


class RepositoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    location: str = Field(min_length=1, max_length=4096)
    credential_type: Literal["password_file", "env_var"] = "password_file"
    credential_ref: str = Field(min_length=1, max_length=4096)
    sentinel_required: bool = False
    initialize: bool = True


class RepositoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    credential_type: Literal["password_file", "env_var"] | None = None
    credential_ref: str | None = None
    sentinel_required: bool | None = None


class ConfirmRequest(BaseModel):
    confirm: bool = False


class UnlockRequest(BaseModel):
    confirm: bool = False
    remove_all: bool = False


class JobCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    repository_id: str
    source_paths: list[str] = Field(min_length=1)
    description: str = ""
    exclude_patterns: list[str] = []
    include_patterns: list[str] = []
    tags: list[str] = []
    one_file_system: bool = False
    follow_symlinks: bool = False
    schedule_enabled: bool = False
    schedule_kind: Literal["hourly", "daily", "weekly", "custom", "manual"] = "manual"
    schedule_expr: str | None = None
    rpo_target_seconds: int | None = None
    verification_interval_seconds: int | None = None
    restore_drill_interval_seconds: int | None = None
    retention_policy: dict[str, Any] = {}
    enabled: bool = True


class JobUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    source_paths: list[str] | None = None
    exclude_patterns: list[str] | None = None
    include_patterns: list[str] | None = None
    tags: list[str] | None = None
    one_file_system: bool | None = None
    follow_symlinks: bool | None = None
    schedule_enabled: bool | None = None
    schedule_kind: Literal["hourly", "daily", "weekly", "custom", "manual"] | None = None
    schedule_expr: str | None = None
    rpo_target_seconds: int | None = None
    verification_interval_seconds: int | None = None
    restore_drill_interval_seconds: int | None = None
    retention_policy: dict[str, Any] | None = None
    enabled: bool | None = None


class RunRequest(BaseModel):
    trigger: Literal["manual", "scheduled", "cli"] = "manual"


class VerificationCreate(BaseModel):
    repository_id: str
    job_id: str | None = None
    mode: Literal["metadata", "read_data_subset", "read_data_full"] = "metadata"
    subset: str | None = None

    @field_validator("subset")
    @classmethod
    def _subset_shape(cls, value: str | None) -> str | None:
        if value is not None and not value.replace("/", "").isdigit():
            raise ValueError("subset must look like 1/10")
        return value


class RestoreTestCreate(BaseModel):
    repository_id: str
    snapshot_id: str
    job_id: str | None = None
    canary_paths: list[str] = []
    manifest: dict[str, str] = {}
    comparison_mode: Literal["exact_manifest", "restic_verify_only", "source_comparison"] = (
        "restic_verify_only"
    )


class RestorePreviewRequest(BaseModel):
    repository_id: str
    snapshot_id: str
    target_path: str
    overwrite: Literal["never", "if-changed", "if-newer", "always"] = "never"
    subpath: str | None = None
    include_patterns: list[str] = []
    exclude_patterns: list[str] = []
    delete: bool = False
    verify: bool = True
    sparse: bool = True


class RestoreExecuteRequest(BaseModel):
    operation_id: str
    preview_token: str = Field(min_length=16)
    typed_target_path: str | None = None


class RetentionPreviewRequest(BaseModel):
    repository_id: str
    job_id: str
    policy: dict[str, Any]
    prune: bool = False


class RetentionApplyRequest(RetentionPreviewRequest):
    preview_token: str = Field(min_length=16)
    allow_zero_keep: bool = False
    confirm: bool = False


class ScheduleModeRequest(BaseModel):
    mode: Literal["user", "system"] = "user"


class ReportRequest(BaseModel):
    kind: Literal["recovery", "status", "audit"]
    format: Literal["json", "md", "html"] = "json"
    ref: str | None = None


class SettingsPatch(BaseModel):
    values: dict[str, Any]


# -- serialisers --------------------------------------------------------
def repository_out(repo: Repository) -> dict[str, Any]:
    return {
        "id": repo.id,
        "name": repo.name,
        "backend_type": repo.backend_type,
        "location": repo.location,
        "sentinel_required": repo.sentinel_required,
        "credential_type": repo.credential_type,
        "credential_ref": repo.credential_ref,
        "restic_repo_id": repo.restic_repo_id,
        "is_initialized": repo.is_initialized,
        "availability_state": repo.availability_state,
        "last_probe_at": iso(repo.last_probe_at),
        "last_error_code": repo.last_error_code,
        "last_error_message": repo.last_error_message,
        "total_bytes": repo.total_bytes,
        "used_bytes": repo.used_bytes,
        "free_bytes": repo.free_bytes,
        "inodes_total": repo.inodes_total,
        "inodes_free": repo.inodes_free,
        "snapshot_count": repo.snapshot_count,
        "compression_ratio": repo.compression_ratio,
        "created_at": iso(repo.created_at),
        "updated_at": iso(repo.updated_at),
    }


def job_out(job: BackupJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "name": job.name,
        "description": job.description,
        "repository_id": job.repository_id,
        "source_paths": job.source_paths,
        "exclude_patterns": job.exclude_patterns,
        "include_patterns": job.include_patterns,
        "one_file_system": job.one_file_system,
        "follow_symlinks": job.follow_symlinks,
        "tags": job.tags,
        "schedule_enabled": job.schedule_enabled,
        "schedule_kind": job.schedule_kind,
        "schedule_expr": job.schedule_expr,
        "rpo_target_seconds": job.rpo_target_seconds,
        "verification_interval_seconds": job.verification_interval_seconds,
        "restore_drill_interval_seconds": job.restore_drill_interval_seconds,
        "retention_policy": job.retention_policy,
        "enabled": job.enabled,
        "last_run_id": job.last_run_id,
        "last_full_success_at": iso(job.last_full_success_at),
        "last_verification_id": job.last_verification_id,
        "last_restore_drill_id": job.last_restore_drill_id,
        "verification_state": job.verification_state,
        "created_at": iso(job.created_at),
        "updated_at": iso(job.updated_at),
    }


def run_out(run: JobRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "job_id": run.job_id,
        "repository_id": run.repository_id,
        "trigger": run.trigger,
        "status": run.status,
        "exit_code": run.exit_code,
        "snapshot_id": run.snapshot_id,
        "snapshot_short_id": run.snapshot_short_id,
        "files_new": run.files_new,
        "files_changed": run.files_changed,
        "files_unmodified": run.files_unmodified,
        "data_added_bytes": run.data_added_bytes,
        "total_files_processed": run.total_files_processed,
        "total_bytes_processed": run.total_bytes_processed,
        "duration_seconds": run.duration_seconds,
        "started_at": iso(run.started_at),
        "ended_at": iso(run.ended_at),
        "pid": run.pid,
        "error_code": run.error_code,
        "error_message": run.error_message,
        "restic_version": run.restic_version,
    }


def verification_out(v: Verification) -> dict[str, Any]:
    return {
        "id": v.id,
        "repository_id": v.repository_id,
        "job_id": v.job_id,
        "snapshot_id": v.snapshot_id,
        "mode": v.mode,
        "subset_spec": v.subset_spec,
        "status": v.status,
        "exit_code": v.exit_code,
        "errors_found_count": v.errors_found_count,
        "broken_packs": v.broken_packs,
        "suggest_repair_index": v.suggest_repair_index,
        "duration_seconds": v.duration_seconds,
        "started_at": iso(v.started_at),
        "ended_at": iso(v.ended_at),
        "details": v.details,
        "error_message": v.error_message,
    }


def drill_out(t: RestoreTest) -> dict[str, Any]:
    return {
        "id": t.id,
        "repository_id": t.repository_id,
        "job_id": t.job_id,
        "snapshot_id": t.snapshot_id,
        "comparison_mode": t.comparison_mode,
        "status": t.status,
        "files_checked": t.files_checked,
        "mismatches_count": t.mismatches_count,
        "bytes_verified": t.bytes_verified,
        "duration_seconds": t.duration_seconds,
        "temp_dir_cleaned": t.temp_dir_cleaned,
        "findings": t.findings,
        "started_at": iso(t.started_at),
        "ended_at": iso(t.ended_at),
    }


def restore_out(o: RestoreOperation) -> dict[str, Any]:
    return {
        "id": o.id,
        "repository_id": o.repository_id,
        "job_id": o.job_id,
        "snapshot_id": o.snapshot_id,
        "subpath": o.subpath,
        "include_patterns": o.include_patterns,
        "exclude_patterns": o.exclude_patterns,
        "target_path": o.target_path,
        "overwrite_mode": o.overwrite_mode,
        "delete_extraneous": o.delete_extraneous,
        "verify_after_restore": o.verify_after_restore,
        "conflicts_detected_count": o.conflicts_detected_count,
        "files_restored": o.files_restored,
        "files_skipped": o.files_skipped,
        "bytes_restored": o.bytes_restored,
        "duration_seconds": o.duration_seconds,
        "status": o.status,
        "verification_passed": o.verification_passed,
        "exit_code": o.exit_code,
        "started_at": iso(o.started_at),
        "ended_at": iso(o.ended_at),
        "error_message": o.error_message,
    }


def retention_out(o: RetentionOperation) -> dict[str, Any]:
    return {
        "id": o.id,
        "repository_id": o.repository_id,
        "job_id": o.job_id,
        "policy": o.policy,
        "mode": o.mode,
        "prune_requested": o.prune_requested,
        "snapshots_kept_count": o.snapshots_kept_count,
        "snapshots_removed_count": o.snapshots_removed_count,
        "removed_snapshot_ids": o.removed_snapshot_ids,
        "reclaimed_bytes": o.reclaimed_bytes,
        "status": o.status,
        "exit_code": o.exit_code,
        "started_at": iso(o.started_at),
        "ended_at": iso(o.ended_at),
        "error_message": o.error_message,
    }


def finding_out(f: HealthFinding) -> dict[str, Any]:
    return {
        "id": f.id,
        "rule_id": f.rule_id,
        "fingerprint": f.fingerprint,
        "severity": f.severity,
        "status": f.status,
        "title": f.title,
        "explanation": f.explanation,
        "evidence": f.evidence,
        "affected_type": f.affected_type,
        "affected_id": f.affected_id,
        "recommended_action": f.recommended_action,
        "detected_at": iso(f.detected_at),
        "last_seen_at": iso(f.last_seen_at),
        "acknowledged_at": iso(f.acknowledged_at),
        "resolved_at": iso(f.resolved_at),
    }


def notification_out(n: Notification) -> dict[str, Any]:
    return {
        "id": n.id,
        "finding_id": n.finding_id,
        "channel": n.channel,
        "severity": n.severity,
        "title": n.title,
        "message": n.message,
        "read_at": iso(n.read_at),
        "delivery_status": n.delivery_status,
        "created_at": iso(n.created_at),
    }


def audit_out(e: AuditEvent) -> dict[str, Any]:
    return {
        "id": e.id,
        "actor": e.actor,
        "action": e.action,
        "resource_type": e.resource_type,
        "resource_id": e.resource_id,
        "outcome": e.outcome,
        "request_id": e.request_id,
        "metadata": e.metadata_redacted,
        "created_at": iso(e.created_at),
    }


def snapshot_out(item: dict[str, Any]) -> dict[str, Any]:
    return item
