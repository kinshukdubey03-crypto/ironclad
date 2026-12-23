# AGENTS.md — IRONCLAD repository rules

Durable rules for any contributor or agent working in this repository.

## Product invariant

A backup is only considered recoverable when the repository structure is verified
**and** contents have been restored and checked. Never report success from a
zero exit code alone. Never fabricate metrics, progress, health, or RPO/RTO.

## Commands

```bash
# Backend
.venv/bin/ruff check backend/src backend/tests scripts
.venv/bin/mypy
.venv/bin/pytest -q                    # unit + integration (real restic)
.venv/bin/python scripts/check_secrets.py --history
IRONCLAD_RESTIC_BIN=$PWD/.tools/restic .venv/bin/pytest -q   # explicit restic path
.venv/bin/python scripts/export_openapi.py --check

# Frontend
cd frontend && npm run lint && npm run typecheck && npm run test -- --run && npm run build
```

`.tools/restic` is auto-discovered; `IRONCLAD_RESTIC_BIN` overrides it. Integration
tests are skipped with a clear message when restic is absent — they are never
silently mocked.

## Architecture invariants

- `backend/src/ironclad/{config,logging,security,db,locking,engines,scheduling,services,api,cli}`
  is the only code root. CLI and API both call `services/`; no duplicate logic.
- All restic calls go through `engines/restic/adapter.py`, which uses
  `security/subprocess_runner.py`. `shell=True`, `os.system`, and string
  interpolation of commands are forbidden.
- Every restic mutation runs under an `fcntl.flock` in the runtime lock dir
  (`locking/locks.py`); read-only inspect commands use `--no-lock` where valid.
- Snapshots are tagged `ironclad-job:<id>`; backup and forget always pass
  `--group-by paths,tags` so retention cannot cross jobs.
- Passwords are only referenced (`password_file`, `env_var`). Their values never
  enter SQLite, logs, audit rows, API responses, or argv. `password_command`
  credentials are not supported in v1.0.0 and are rejected everywhere.
- Restore defaults to `--overwrite never`. `--delete` requires include/exclude.
- Health must answer `UNKNOWN` when a fact cannot be measured.

## Security constraints

- No secrets in git. Run `scripts/check_secrets.py` before each commit.
- `0600` files for token/password/db; `0700` dirs.
- Snapshot IDs validated against `^[0-9a-f]{8,64}$`.
- Destination blocklist: `/`, `/bin`, `/sbin`, `/usr`, `/lib`, `/lib64`, `/boot`,
  `/dev`, `/proc`, `/sys`, `/run`, `/etc`, and the repository path.
- Bind loopback only unless explicitly overridden with auth configured.

## Testing constraints

- Tests use `tmp_path`/`mktemp` only. Never write outside temp dirs.
- Never weaken an assertion or skip a check to make CI green.

## GitHub workflow

- Work is committed in conventional commits and pushed to the private WIP repo.
- Visibility flips to public only after CI is green and history is secret-free.
