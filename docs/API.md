# HTTP API

Base path: `/api/v1`. The interactive schema is at `/api/docs` and the machine
schema is at `/api/openapi.json`. A committed copy lives at
[docs/openapi.json](openapi.json) and is generated with
`python scripts/export_openapi.py`.

## Authentication

`GET /health/live` is the only unauthenticated route and returns exactly
`{"status":"ok"}`.

Every other route needs either:

- a session cookie from `POST /auth/session`, or
- `Authorization: Bearer <token>` with the bootstrap token.

```bash
TOKEN=$(cat ~/.config/ironclad/api_token)
curl -s -X POST http://127.0.0.1:8742/api/v1/auth/session \
  -H 'Content-Type: application/json' \
  -d "{\"token\":\"$TOKEN\"}" -c cookies.txt
```

The response contains `csrf_token`. Cookie-authenticated mutations must send it
as `X-IRC-CSRF` and must come from the same origin. Bearer requests do not need
CSRF. Failed logins are rate limited. Tokens are compared in constant time.

## Error envelope

```json
{
  "error": {
    "code": "NOT_FOUND",
    "message": "job ... not found",
    "details": null,
    "hint": "",
    "request_id": "d5c0..."
  }
}
```

| Status | Typical codes |
| --- | --- |
| 401 | `UNAUTHORIZED` |
| 403 | `CSRF_REJECTED`, `ORIGIN_REJECTED`, `FORBIDDEN` |
| 404 | `NOT_FOUND` |
| 409 | `CONFLICT`, `REPOSITORY_LOCKED` |
| 422 | `VALIDATION`, `CONFIRMATION_REQUIRED`, `PREVIEW_REQUIRED` |
| 429 | `RATE_LIMITED` |
| 500 | `INTERNAL` |

## Routes

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health/live` | Liveness only, no auth. |
| GET | `/health` | Evaluated health rules. |
| POST | `/auth/session` | Exchange a token for a session. |
| GET | `/auth/me` | Current actor and CSRF token. |
| DELETE | `/auth/session` | Revoke the session. |
| GET | `/overview` | Readiness, assurance, alerts, runs, storage. |
| GET | `/system/doctor` | Environment and security checks. |
| GET | `/system/capabilities` | restic version, advisories, backend matrix. |
| GET | `/settings` | Stored and effective settings. |
| PATCH | `/settings` | Store allowlisted `ui.`/`thresholds.`/`defaults.` keys. |
| GET | `/storage` | Capacity, inodes, mount and sentinel facts. |
| GET | `/intelligence/rpo-rto` | RPO/RTO for the system and per job. |
| GET | `/repositories` | List repositories. |
| POST | `/repositories` | Add and optionally initialise. |
| PATCH | `/repositories/{id}` | Change name, credential reference, sentinel. |
| DELETE | `/repositories/{id}` | Remove the record (body `{"confirm":true}`). |
| POST | `/repositories/{id}/init` | `restic init`. |
| POST | `/repositories/{id}/probe` | Refresh availability and stats. |
| GET | `/repositories/{id}/locks` | restic locks. |
| POST | `/repositories/{id}/unlock` | Unlock, requires confirmation. |
| GET | `/repositories/backends/matrix` | Backend support matrix. |
| GET | `/jobs` | List jobs. |
| POST | `/jobs` | Create a job. |
| GET | `/jobs/{id}` | Job detail. |
| PATCH | `/jobs/{id}` | Update a job. |
| DELETE | `/jobs/{id}` | Delete a job and its history. |
| POST | `/jobs/{id}/enable`, `/disable` | Toggle the job. |
| POST | `/jobs/{id}/run` | Queue a run, returns `202`. |
| GET | `/jobs/{id}/runs` | Run history, `limit`/`offset`. |
| GET | `/runs/{id}` | Run detail. |
| POST | `/runs/{id}/cancel` | Cancel a running run. |
| GET | `/runs/{id}/logs` | Persisted JSONL events. |
| GET | `/runs/{id}/stream` | Server-sent events for the run. |
| GET | `/snapshots?repository_id=` | Snapshots with assurance. |
| GET | `/snapshots/{id}?repository_id=` | Snapshot detail. |
| GET | `/snapshots/{id}/ls?repository_id=` | Bounded lazy tree listing. |
| GET | `/verifications` | Check history. |
| POST | `/verifications` | Run a metadata, subset or full check. |
| GET | `/restore-tests` | Drill history. |
| POST | `/restore-tests` | Run an isolated restore drill. |
| POST | `/restores/preview` | Scan conflicts and free space, issue a token. |
| POST | `/restores/execute` | Execute with the preview token. |
| GET | `/restores` | Restore history. |
| GET | `/restores/{id}` | Restore detail. |
| GET | `/restores/{id}/report?format=json\|md\|html` | Recovery report. |
| GET | `/schedules` | Job schedules and live state. |
| GET | `/schedules/{job_id}/preview-units?mode=user\|system` | Rendered units. |
| POST | `/schedules/{job_id}/install` | Install units. |
| POST | `/schedules/{job_id}/sync` | Refresh state and missed runs. |
| DELETE | `/schedules/{job_id}?mode=` | Remove managed units. |
| POST | `/retention/preview` | Dry run and token. |
| POST | `/retention/apply` | Apply with the token. |
| GET | `/retention/history` | Retention operations. |
| GET | `/findings` | Health findings. |
| POST | `/findings/{id}/ack` | Acknowledge a finding. |
| GET | `/notifications` | In-app notifications. |
| POST | `/notifications/{id}/read` | Mark one as read. |
| GET | `/audit` | Redacted audit events. |
| POST | `/reports/generate` | `status`, `audit` or `recovery` report. |

## Examples

Create a job:

```bash
curl -s -X POST http://127.0.0.1:8742/api/v1/jobs \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"documents","repository_id":"<id>","source_paths":["/home/me/docs"],
       "schedule_kind":"daily","schedule_enabled":true,"rpo_target_seconds":86400}'
```

Run it and follow the log:

```bash
RUN=$(curl -s -X POST http://127.0.0.1:8742/api/v1/jobs/<id>/run \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"trigger":"manual"}' | jq -r .id)
curl -N "http://127.0.0.1:8742/api/v1/runs/$RUN/stream" -H "Authorization: Bearer $TOKEN"
```

The stream sends `data:` JSON lines and ends with
`{"event":"terminal","status":"..."}`. Events include progress, warnings,
errors and the terminal state.

Guided restore:

```bash
PREVIEW=$(curl -s -X POST .../restores/preview -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"repository_id":"<id>","snapshot_id":"<id>","target_path":"/srv/restore-test"}')
# Review conflicts, then:
curl -s -X POST .../restores/execute -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d "{\"operation_id\":\"$(jq -r .operation_id <<<\"$PREVIEW\")\",
       \"preview_token\":\"$(jq -r .preview_token <<<\"$PREVIEW\")\"}"
```

Overwrite or delete restores additionally require `typed_target_path` equal to
the target. Tokens are single use and expire.

## Pagination and limits

`limit` and `offset` are bounded (maximum 500 for most lists, 1000 for snapshot
trees). Request bodies are capped by `IRONCLAD_MAX_REQUEST_BYTES`. Snapshot tree
listings are truncated with `truncated: true` rather than loading a huge tree.
