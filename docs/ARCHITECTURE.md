# Architecture

## Shape

IRONCLAD is one Python service with three entry points that share a service layer:

```
CLI (Typer) ──┐
HTTP API ─────┼──► Services ──► restic adapter ──► restic CLI
systemd ──────┘        │
                       ├──► SQLite (WAL)
                       ├──► JSONL run logs
                       └──► audit + notifications
```

Nothing outside the service layer calls `restic` directly. The API and CLI never
launch shells: `ironclad.security.subprocess_runner` starts argument lists with
`shell=False`, a scrubbed environment, bounded output and a process group that
is killed as a whole on timeout or cancellation.

## Packages

| Path | Responsibility |
| --- | --- |
| `api/` | FastAPI app, routes, schemas, error envelope, middleware. |
| `cli/` | Typer commands. Same services as the API. |
| `config.py` | `IRONCLAD_*` settings, XDG paths, bind policy. |
| `db/` | SQLAlchemy models, session/pragmas, integrity check, orphan reconciliation. |
| `engines/` | restic adapter, capability detection, JSON parsers, exit-code mapping. |
| `locking/` | `fcntl.flock` repository and job locks with owner metadata. |
| `scheduling/` | OnCalendar validation, hardened unit rendering, live systemd state. |
| `security/` | Password files, redaction, path validation, constant-time auth, subprocess runner. |
| `services/` | Audit, repositories, jobs, backups, verification, restores, retention, storage, health, intelligence, notifications, reports, doctor, overview, schedules. |

## Data model (13 tables)

`repositories`, `backup_jobs`, `job_runs`, `snapshots`, `verifications`,
`restore_tests`, `restore_operations`, `retention_operations`, `schedule_state`,
`health_findings`, `notifications`, `audit_events`, `settings`.

Snapshots are also present in restic. SQLite stores metadata that restic does not
keep: run results, check evidence, drill hashes, preview tokens and audit rows.
A restic repository remains fully usable without IRONCLAD.

## Run lifecycle

1. The API accepts `POST /jobs/{id}/run` and returns `202` with a `QUEUED` run.
2. A worker thread takes the repository lock then the job lock.
3. The adapter runs `restic backup --json` with the password passed through
   `RESTIC_PASSWORD_FILE` (temporary file, mode `0600`, deleted in `finally`).
4. Progress events are written as JSONL and streamed over SSE.
5. Exit code 0 is `SUCCEEDED`; 3 is `PARTIAL_SUCCESS`; others map to typed
   outcomes. `PARTIAL_SUCCESS` is never counted as a recovery point.
6. Snapshot assurance is recomputed from recorded checks and drills.

## Assurance ladder

```
UNVERIFIED → BACKUP_ONLY → STRUCTURE_CHECKED → DATA_CHECKED
                                 → RESTORE_DRILL_PASSED
                                 → VERIFICATION_OVERDUE / VERIFICATION_FAILED
```

`BACKUP_ONLY` means a snapshot exists. It does not mean the data is recoverable.
RPO uses only full `SUCCEEDED` runs. RTO uses measured restore durations and
reports `INSUFFICIENT_DATA` when there are no samples.

## Security boundaries

- Loopback bind by default; remote bind needs an explicit flag and an existing token.
- Session cookies are `HttpOnly`, `SameSite=Strict`, signed with a private key.
- Cookie mutations need a CSRF header and a same-origin `Origin`/`Referer`.
- Repository passwords exist only in memory and a temporary file. They are never
  written to SQLite, argv, logs or HTTP responses.
- Restore targets are absolute, validated, and refused when they are system
  paths or inside the repository.
- Destructive operations require a single-use preview token; overwrite or delete
  also requires the exact target path.

## What is deliberately not here

No plugin execution, no shell hooks, no `password_command` credentials, no
cloud backends in v1.0.0, and no claim that a locally writable repository protects
against ransomware.
