"""SQLAlchemy 2.x models for every IRONCLAD table."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    """Naive UTC timestamps keep SQLite comparisons unambiguous."""
    return datetime.now(UTC).replace(tzinfo=None)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[str]: JSON}  # noqa: RUF012 - consumed by SQLAlchemy


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    backend_type: Mapped[str] = mapped_column(String(32), default="local", nullable=False)
    location: Mapped[str] = mapped_column(Text, nullable=False)
    sentinel_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    credential_type: Mapped[str] = mapped_column(String(32), default="password_file")
    credential_ref: Mapped[str] = mapped_column(Text, default="")
    restic_repo_id: Mapped[str | None] = mapped_column(String(128))
    is_initialized: Mapped[bool] = mapped_column(Boolean, default=False)
    availability_state: Mapped[str] = mapped_column(String(32), default="UNKNOWN")
    last_probe_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error_code: Mapped[str | None] = mapped_column(String(64))
    last_error_message: Mapped[str | None] = mapped_column(Text)
    total_bytes: Mapped[int | None] = mapped_column(Integer)
    used_bytes: Mapped[int | None] = mapped_column(Integer)
    free_bytes: Mapped[int | None] = mapped_column(Integer)
    inodes_total: Mapped[int | None] = mapped_column(Integer)
    inodes_free: Mapped[int | None] = mapped_column(Integer)
    snapshot_count: Mapped[int | None] = mapped_column(Integer)
    compression_ratio: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint(
            "credential_type IN ('password_file','env_var','password_command')",
            name="ck_repo_cred_type",
        ),
        CheckConstraint(
            "availability_state IN ('AVAILABLE','OFFLINE','MISSING','LOCKED',"
            "'AUTH_FAILED','CORRUPTED','UNKNOWN')",
            name="ck_repo_availability",
        ),
        Index("ix_repo_name", "name"),
        Index("ix_repo_created", "created_at"),
    )


class BackupJob(Base):
    __tablename__ = "backup_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    source_paths: Mapped[list[str]] = mapped_column(JSON, default=list)
    exclude_patterns: Mapped[list[str]] = mapped_column(JSON, default=list)
    include_patterns: Mapped[list[str]] = mapped_column(JSON, default=list)
    one_file_system: Mapped[bool] = mapped_column(Boolean, default=False)
    follow_symlinks: Mapped[bool] = mapped_column(Boolean, default=False)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    schedule_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    schedule_kind: Mapped[str] = mapped_column(String(16), default="manual")
    schedule_expr: Mapped[str | None] = mapped_column(String(128))
    rpo_target_seconds: Mapped[int | None] = mapped_column(Integer)
    verification_interval_seconds: Mapped[int | None] = mapped_column(Integer)
    restore_drill_interval_seconds: Mapped[int | None] = mapped_column(Integer)
    retention_policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_id: Mapped[str | None] = mapped_column(String(64))
    last_full_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_verification_id: Mapped[str | None] = mapped_column(String(64))
    last_restore_drill_id: Mapped[str | None] = mapped_column(String(64))
    verification_state: Mapped[str] = mapped_column(String(32), default="UNVERIFIED")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint(
            "schedule_kind IN ('hourly','daily','weekly','custom','manual')",
            name="ck_job_schedule_kind",
        ),
        Index("ix_job_repo", "repository_id", "created_at"),
        Index("ix_job_enabled", "enabled"),
    )


class JobRun(Base):
    __tablename__ = "job_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    job_id: Mapped[str] = mapped_column(ForeignKey("backup_jobs.id"), nullable=False)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), default="manual")
    status: Mapped[str] = mapped_column(String(24), default="QUEUED")
    exit_code: Mapped[int | None] = mapped_column(Integer)
    snapshot_id: Mapped[str | None] = mapped_column(String(64))
    snapshot_short_id: Mapped[str | None] = mapped_column(String(16))
    files_new: Mapped[int | None] = mapped_column(Integer)
    files_changed: Mapped[int | None] = mapped_column(Integer)
    files_unmodified: Mapped[int | None] = mapped_column(Integer)
    data_added_bytes: Mapped[int | None] = mapped_column(Integer)
    total_files_processed: Mapped[int | None] = mapped_column(Integer)
    total_bytes_processed: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    pid: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    log_excerpt_redacted: Mapped[str | None] = mapped_column(Text)
    restic_version: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED','RUNNING','SUCCEEDED','PARTIAL_SUCCESS','FAILED',"
            "'CANCELLED','TIMED_OUT','INTERRUPTED')",
            name="ck_run_status",
        ),
        CheckConstraint("trigger IN ('manual','scheduled','cli')", name="ck_run_trigger"),
        Index("ix_run_job_started", "job_id", "started_at"),
        Index("ix_run_repo_created", "repository_id", "started_at"),
        Index("ix_run_status", "status"),
    )


class Verification(Base):
    __tablename__ = "verifications"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(64))
    snapshot_id: Mapped[str | None] = mapped_column(String(64))
    mode: Mapped[str] = mapped_column(String(24), default="metadata")
    subset_spec: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    exit_code: Mapped[int | None] = mapped_column(Integer)
    errors_found_count: Mapped[int | None] = mapped_column(Integer)
    broken_packs: Mapped[list[str]] = mapped_column(JSON, default=list)
    suggest_repair_index: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "mode IN ('metadata','read_data_subset','read_data_full')", name="ck_ver_mode"
        ),
        CheckConstraint(
            "status IN ('RUNNING','PASSED','FAILED','INTERRUPTED')", name="ck_ver_status"
        ),
        Index("ix_ver_repo_created", "repository_id", "started_at"),
    )


class RestoreOperation(Base):
    __tablename__ = "restore_operations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(64))
    snapshot_id: Mapped[str] = mapped_column(String(64), nullable=False)
    subpath: Mapped[str | None] = mapped_column(Text)
    include_patterns: Mapped[list[str]] = mapped_column(JSON, default=list)
    exclude_patterns: Mapped[list[str]] = mapped_column(JSON, default=list)
    target_path: Mapped[str] = mapped_column(Text, nullable=False)
    overwrite_mode: Mapped[str] = mapped_column(String(16), default="never")
    delete_extraneous: Mapped[bool] = mapped_column(Boolean, default=False)
    verify_after_restore: Mapped[bool] = mapped_column(Boolean, default=True)
    preview_token_hash: Mapped[str | None] = mapped_column(String(64))
    conflicts_detected_count: Mapped[int | None] = mapped_column(Integer)
    files_restored: Mapped[int | None] = mapped_column(Integer)
    files_skipped: Mapped[int | None] = mapped_column(Integer)
    bytes_restored: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(24), default="PLANNED")
    verification_passed: Mapped[bool | None] = mapped_column(Boolean)
    exit_code: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)
    report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    __table_args__ = (
        CheckConstraint(
            "overwrite_mode IN ('never','if-changed','if-newer','always')",
            name="ck_restore_overwrite",
        ),
        CheckConstraint(
            "status IN ('PLANNED','PREVIEWED','RUNNING','SUCCEEDED','FAILED',"
            "'CANCELLED','BLOCKED')",
            name="ck_restore_status",
        ),
        Index("ix_restore_repo_created", "repository_id", "started_at"),
    )


class RestoreTest(Base):
    __tablename__ = "restore_tests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(64))
    snapshot_id: Mapped[str] = mapped_column(String(64), nullable=False)
    selection: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    temp_dir_cleaned: Mapped[bool] = mapped_column(Boolean, default=False)
    comparison_mode: Mapped[str] = mapped_column(String(32), default="exact_manifest")
    files_checked: Mapped[int | None] = mapped_column(Integer)
    mismatches_count: Mapped[int | None] = mapped_column(Integer)
    bytes_verified: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    findings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint(
            "comparison_mode IN ('exact_manifest','restic_verify_only','source_comparison')",
            name="ck_drill_mode",
        ),
        CheckConstraint("status IN ('RUNNING','PASSED','FAILED','INTERRUPTED')", name="ck_drill_status"),
        Index("ix_drill_repo_created", "repository_id", "started_at"),
    )


class RetentionOperation(Base):
    __tablename__ = "retention_operations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id"), nullable=False)
    job_id: Mapped[str | None] = mapped_column(String(64))
    policy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    mode: Mapped[str] = mapped_column(String(16), default="dry_run")
    prune_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    preview_token_hash: Mapped[str | None] = mapped_column(String(64))
    snapshots_kept_count: Mapped[int | None] = mapped_column(Integer)
    snapshots_removed_count: Mapped[int | None] = mapped_column(Integer)
    removed_snapshot_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    reclaimed_bytes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), default="RUNNING")
    exit_code: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("mode IN ('dry_run','apply')", name="ck_ret_mode"),
        Index("ix_ret_repo_created", "repository_id", "started_at"),
    )


class ScheduleState(Base):
    __tablename__ = "schedule_states"

    job_id: Mapped[str] = mapped_column(ForeignKey("backup_jobs.id"), primary_key=True)
    scheduler_backend: Mapped[str] = mapped_column(String(24), default="manual")
    unit_name: Mapped[str | None] = mapped_column(String(160))
    installed: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime)
    expected_prev_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    missed_run: Mapped[bool] = mapped_column(Boolean, default=False)
    sync_status: Mapped[str] = mapped_column(String(20), default="NOT_INSTALLED")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "sync_status IN ('SYNCED','DRIFTED','NOT_INSTALLED','UNSUPPORTED','ERROR')",
            name="ck_sched_status",
        ),
    )


class HealthFinding(Base):
    __tablename__ = "health_findings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    rule_id: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE")
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="")
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    affected_type: Mapped[str] = mapped_column(String(16), default="system")
    affected_id: Mapped[str | None] = mapped_column(String(64))
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)

    __table_args__ = (
        CheckConstraint("severity IN ('INFO','WARNING','CRITICAL')", name="ck_finding_sev"),
        CheckConstraint(
            "status IN ('ACTIVE','ACKNOWLEDGED','RESOLVED')", name="ck_finding_status"
        ),
        Index("ix_finding_sev_resolved", "severity", "resolved_at"),
        Index("ix_finding_rule", "rule_id"),
    )


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    finding_id: Mapped[str | None] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(16), default="in_app")
    severity: Mapped[str] = mapped_column(String(16), default="INFO")
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="")
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    delivery_status: Mapped[str] = mapped_column(String(24), default="DELIVERED")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (Index("ix_notif_created", "created_at"),)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    actor: Mapped[str] = mapped_column(String(16), default="system")
    action: Mapped[str] = mapped_column(String(96), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(32), default="system")
    resource_id: Mapped[str | None] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16), default="SUCCESS")
    request_id: Mapped[str | None] = mapped_column(String(64))
    metadata_redacted: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (
        CheckConstraint("outcome IN ('SUCCESS','FAILURE','DENIED')", name="ck_audit_outcome"),
        Index("ix_audit_created", "created_at"),
        Index("ix_audit_action", "action"),
    )


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class PreviewToken(Base):
    __tablename__ = "preview_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    action_type: Mapped[str] = mapped_column(String(24), nullable=False)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (
        CheckConstraint(
            "action_type IN ('restore','retention_apply','unlock')", name="ck_token_action"
        ),
        UniqueConstraint("token_hash", name="uq_token_hash"),
    )


ALL_MODELS = (
    Repository,
    BackupJob,
    JobRun,
    Verification,
    RestoreOperation,
    RestoreTest,
    RetentionOperation,
    ScheduleState,
    HealthFinding,
    Notification,
    AuditEvent,
    Setting,
    PreviewToken,
)
