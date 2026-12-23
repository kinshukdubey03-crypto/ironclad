# IRONCLAD build state

Live checklist. Each entry records the command and the observed result.

Repo: `kinshukdubey03-crypto/ironclad`
Environment: Arch Linux, x86_64, Python 3.14.9, Node 22.14.0, restic 0.20.0
(`.tools/restic`, downloaded from the official release), Docker daemon
available, systemd user bus running.

## Phase checklist

- [x] Phase 0 — Environment probe
- [x] Phase 1 — Control files, skeleton, private repo
  - `.gitignore`, `AGENTS.md`, `LICENSE`, `README.md`, `SECURITY.md`
  - `scripts/check_secrets.py` — tracked files and full history
- [x] Phase 2 — Foundations
  - settings, XDG paths with `0700`, JSON logging with redaction
  - auth, CSRF, origin checks, one-way bootstrap token on disk
  - 13 SQLAlchemy tables, WAL, quick_check, orphan reconciliation, flock locks
- [x] Phase 3 — restic engine and backups
  - capability detection and advisories
  - typed adapter, JSON parsers, exit-code mapping
  - repository, job, backup services; temporary `0600` password file
- [x] Phase 4 — Verification and restore
  - metadata, subset and full checks; broken-pack reporting
  - isolated restore drills with SHA-256 evidence and cleanup
  - preview/execute restore with single-use token and typed confirmation
- [x] Phase 5 — Scheduling, retention, storage
  - OnCalendar validation, hardened units, live state, drift and missed runs
  - preview-mandatory retention with zero-keep guard and tag isolation
  - `statvfs` capacity/inodes and sentinel checks
- [x] Phase 6 — Intelligence, health, notifications, reports
  - H-001..H-014 with dedupe, acknowledge, in-app and optional SMTP
  - RPO from full successes; RTO only from measured restores
  - empty installations report WARNING, not HEALTHY
- [x] Phase 7 — API and CLI
  - `/api/v1` routes, error envelope, CSRF, SSE at `/runs/{id}/stream`
  - OpenAPI export (`docs/openapi.json`)
  - Typer CLI sharing the same services
- [x] Phase 8 — Web dashboard
  - 12 sections, dark SRE theme, keyboard focus, responsive nav
  - real API wiring, SSE log drawer, restore wizard, report view
- [x] Phase 9 — Tests and static checks
  - `ruff check` — clean
  - `mypy` — clean, 69 source files
  - `pytest` — 54 passed, including real-restic integration
  - `vitest` — 9 passed
  - `playwright test` — 3 passed (login, 12-section nav, restore guard)
  - `bandit` — 0 medium/high, 3 low
- [x] Phase 10 — Packaging
  - installer and uninstaller, systemd unit template
  - multi-stage Dockerfile and hardened compose file
  - GitHub Actions: secret scan, backend 3.11/3.12, frontend, container build
- [x] Phase 11 — Documentation and screenshots
  - README and nine guides, SECURITY.md, CHANGELOG
  - 12 screenshots captured from a seeded instance
- [x] Phase 12 — Publish, CI watch, release

- CI run 51285872220: secret scan, backend 3.11 and 3.12, frontend and container
  build all succeeded. History scan is part of the workflow.
- Installer tested with an isolated HOME and `NO_START=1`: venv, wheel install,
  dashboard copy, token `0600`, unit written, `ironclad --version` and `doctor`
  both succeeded.
- Release artifacts: `ironclad_backup-1.0.0-py3-none-any.whl` and `.tar.gz`,
  wheel includes the built dashboard under `ironclad/webui`.

## Evidence highlights

- Real restic flow: repository `AVAILABLE`, run `SUCCEEDED` exit 0, snapshot
  assurance `RESTORE_DRILL_PASSED` after check and drill, restore executed into a
  temp target with the file content compared, retention preview 0 removed / 1 kept.
- API smoke: 52 OpenAPI paths, login, CSRF rejected with a wrong header, 401
  envelope, SSE stream, security headers.
- Corrupted pack test: a pack byte was changed and a subset check returned
  `FAILED` with errors recorded.
- Docker image built locally (`ironclad:local`, 376 MB) and run: liveness 200,
dashboard 200, token created with mode 0600 inside `/config`. The first build
showed a real bug: `serve` validated the remote bind before creating the token,
so the container exited. The order is fixed and the rebuilt image was re-tested.
- Playwright uses the fallback Chromium build for Ubuntu 24.04 on Arch.

## Known limitations

- Only the local restic backend is selectable. SFTP, S3 and rclone are listed as
  roadmap in the backend matrix.
- systemd timers are not available in the container; scheduling reports
  `MANUAL_ONLY`.
- No TLS termination. Use a reverse proxy for non-loopback access.
- A locally writable repository is not ransomware-proof. Keep an offline copy.
