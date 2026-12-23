# IRONCLAD

**Your data. Protected. Verified. Recoverable.**

IRONCLAD is a self-hosted Linux backup and disaster recovery platform built on
[restic](https://restic.net). It does not invent a new archive format: your
repository stays a standard restic repository that you can open with the
`restic` command even if IRONCLAD is gone.

A backup only counts as recoverable here when the repository structure has been
checked and the contents have actually been restored and hashed.

```text
┌──────────────┐    HTTPS/loopback     ┌────────────────────────────┐
│  Dashboard   │ ────────────────────► │  FastAPI  /api/v1          │
│  React + TS  │ ◄──── SSE logs ────── │  auth, CSRF, audit         │
└──────────────┘                       └─────────────┬──────────────┘
                                                     │ services layer
                          ┌──────────────────────────┼───────────────────────┐
                          ▼                          ▼                       ▼
                 ┌─────────────────┐        ┌─────────────────┐     ┌──────────────┐
                 │  restic engine  │        │  SQLite (WAL)   │     │  systemd     │
                 │  typed adapter  │        │  Alembic stamp  │     │  user timers │
                 └────────┬────────┘        └─────────────────┘     └──────────────┘
                          ▼
                 ┌─────────────────┐
                 │ restic CLI      │
                 │ local repository│
                 └─────────────────┘
```

![IRONCLAD overview](docs/screenshots/01-overview.png)

More screenshots: [docs/screenshots](docs/screenshots).

## What v1.0.0 does

- **Local restic repositories** with real initialisation, probing, lock
  inspection and explicit unlock.
- **Backup jobs** with include/exclude patterns, tags, source validation,
  cancellation and per-run JSONL logs streamed over SSE.
- **Verification**: metadata checks, `--read-data-subset` checks, full
  `--read-data` checks, broken-pack reporting and repair-index hints.
- **Restore drills** into isolated `0700` temporary directories, with SHA-256
  evidence and guaranteed cleanup records.
- **Guided restore**: preview with conflict and free-space checks, a single-use
  preview token, typed confirmation for overwrite or delete, `--overwrite never`
  by default, then optional JSON/Markdown/HTML recovery report.
- **Retention**: policy validation, mandatory dry-run preview, zero-keep guard,
  job-tag isolation, and `prune` as a separate confirmed step.
- **Scheduling**: hardened systemd user or system units, live state read-back,
  drift and missed-run detection, honest `MANUAL_ONLY` mode when systemd is not
  available.
- **Health rules H-001 … H-014** with deduplication, acknowledgement, in-app and
  JSONL notifications, optional SMTP.
- **Honest RPO/RTO**: measured values only, `INSUFFICIENT_DATA` instead of
  invented throughput.
- **Audit trail** with secret redaction, and a 12-section dark SRE dashboard.

Not implemented in v1.0.0: SFTP, S3, rclone and dedicated external-mount
backends. They appear in the backend matrix as read-only roadmap entries and
cannot be selected.

## Requirements

- Linux with Python 3.11 or newer.
- `restic` 0.20.0 or newer recommended. Older versions work with a visible
  advisory for the restore write-escape fix and missing JSON prune output.
- systemd (optional) for automatic schedules. Without it IRONCLAD reports
  `MANUAL_ONLY`.

## Install

```bash
git clone https://github.com/kinshukdubey03-crypto/ironclad.git
cd ironclad
./scripts/install.sh            # user install; --system needs root
(cd frontend && npm ci && npm run build)   # dashboard assets
```

Docker users: `docker compose up -d --build`. See
[docs/INSTALLATION.md](docs/INSTALLATION.md) for all options.

## Quick start (from source)

```bash
git clone https://github.com/kinshukdubey03-crypto/ironclad.git
cd ironclad
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
ironclad init-auth                 # prints the bootstrap token once
printf 'a-long-repository-passphrase\n' > ~/.restic-pass && chmod 600 ~/.restic-pass
ironclad repos add myrepo --location ~/backups/myrepo --credential-file ~/.restic-pass
ironclad jobs create mydata --repo <repo-id> --path /home/me/documents
ironclad jobs run <job-id>
ironclad verify --repo <repo-id> --mode read_data_subset --subset 1/10
ironclad snapshots list --repo <repo-id>
ironclad serve
```

Open `http://127.0.0.1:8742`, then sign in with the bootstrap token.

## Command summary

| Command | Purpose |
| --- | --- |
| `ironclad serve` | API plus built dashboard on `127.0.0.1:8742`. |
| `ironclad doctor [--strict]` | Environment and security checks. |
| `ironclad status` | Readiness, recent runs, repositories. |
| `ironclad repos list\|add\|init\|probe\|locks\|unlock\|remove` | Repository control. |
| `ironclad jobs list\|show\|create\|edit\|run\|enable\|disable\|delete\|history` | Job control. |
| `ironclad snapshots list\|show\|ls\|find` | Snapshot inspection. |
| `ironclad verify` | Repository integrity check. |
| `ironclad restore-test` | Isolated restore drill. |
| `ironclad restore preview\|execute` | Guided restore. |
| `ironclad retention preview\|apply` | Retention with preview token. |
| `ironclad schedule status\|install\|remove\|render` | systemd units. |
| `ironclad findings list\|ack` | Health findings. |
| `ironclad report` | JSON, Markdown or HTML report. |

Every command supports `--json`, `--quiet` and `--no-color`.

Exit codes: `0` OK, `1` error, `2` usage or validation, `3` partial backup,
`4` confirmation or preview token required, `10` repository missing, `11`
repository locked, `12` credential failure.

## Security model in one paragraph

The API binds to loopback. Every `/api/v1` route except `/health/live` needs a
session or bearer token compared in constant time. Cookie mutations need a CSRF
header and a same-origin request. Restic passwords come from a mode-`0600` file
or an environment variable; they never enter SQLite, argv, logs or API
responses. `password_command` credentials are not supported. Restores default to
`--overwrite never`, protected system paths are blocked, and destructive actions
need a single-use preview token. See [SECURITY.md](SECURITY.md) for the full
threat model, including the explicit limit that a writable local repository is
not ransomware-proof.

## Documentation

- [docs/INSTALLATION.md](docs/INSTALLATION.md)
- [docs/CONFIGURATION.md](docs/CONFIGURATION.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/API.md](docs/API.md)
- [docs/BACKUP_GUIDE.md](docs/BACKUP_GUIDE.md)
- [docs/RESTORE_GUIDE.md](docs/RESTORE_GUIDE.md)
- [docs/DISASTER_RECOVERY.md](docs/DISASTER_RECOVERY.md)
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)

## License

MIT. See [LICENSE](LICENSE).
