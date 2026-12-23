# Changelog

All notable changes to IRONCLAD. Format follows Keep a Changelog and semantic
versioning.

## [1.0.0] — 2026-12-23

First stable release. Linux, local restic repositories, single operator.

### Added

- Repository management: restic init, probe, stats, lock inspection and explicit
  unlock. Credential references only; no passwords in SQLite.
- Backup jobs with include/exclude patterns, tags, source validation,
  cancellation, persisted JSONL logs and SSE streaming.
- Verification: metadata, read-data subset and full checks with broken-pack and
  repair-index reporting.
- Restore drills into isolated `0700` temporary directories with SHA-256 evidence
  and guaranteed cleanup.
- Guided restore: metadata preview with conflict and free-space checks,
  single-use preview token, typed confirmation for overwrite/delete, `--overwrite
  never` default, JSON/Markdown/HTML recovery report.
- Retention with mandatory dry-run preview, zero-keep guard, per-job tag
  isolation, and `prune` as a separate confirmed step.
- systemd user/system scheduling with hardened units, live state, drift and
  missed-run detection, and honest `MANUAL_ONLY` fallback.
- Health rules H-001..H-014 with deduplication, acknowledgement, in-app
  notifications and optional SMTP.
- Measured RPO and RTO with `UNKNOWN`/`INSUFFICIENT_DATA` instead of invented
  values.
- Audit trail with redaction at write time.
- 12-section React dashboard and a Typer CLI over the same service layer.
- Installer, uninstaller, multi-stage Docker image, compose file, CI with secret
  scanning, real-restic tests and a container build.

### Security

- Loopback bind by default; remote bind requires an explicit flag and an existing
  token.
- Session cookies `HttpOnly` and `SameSite=Strict`; CSRF header and same-origin
  checks on mutations; constant-time token comparison; login rate limiting.
- Restic passwords passed through a temporary `0600` file, never argv, logs,
  database or API responses.
- Protected restore targets and repository containment checks.

### Known limitations

- Local backend only. `password_command` credentials are not supported.
- No built-in TLS.
- systemd is required for automatic schedules; containers run manual-only.
- A locally writable repository is not ransomware-proof.
