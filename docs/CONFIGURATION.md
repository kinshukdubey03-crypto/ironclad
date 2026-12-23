# Configuration

Configuration comes from environment variables, read once per process. The
dashboard shows effective values but never secret values. Secrets cannot be set
through the API.

## Server and paths

| Variable | Default | Meaning |
| --- | --- | --- |
| `IRONCLAD_HOST` | `127.0.0.1` | Bind address. Non-loopback needs the flag below. |
| `IRONCLAD_PORT` | `8742` | Bind port. |
| `IRONCLAD_ALLOW_REMOTE_BIND` | `false` | Required to bind a non-loopback address. |
| `IRONCLAD_CONFIG_DIR` | XDG config | Token, session key, optional env file. |
| `IRONCLAD_DATA_DIR` | XDG data | SQLite database, logs, reports. |
| `IRONCLAD_RUNTIME_DIR` | XDG runtime | Lock files. |
| `IRONCLAD_DATABASE_URL` | `sqlite:///<data>/ironclad.db` | SQLAlchemy URL. |
| `IRONCLAD_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`. |

Remote binding is refused unless a bootstrap token already exists. IRONCLAD does
not terminate TLS. Put a reverse proxy in front for any non-loopback access.

## restic

| Variable | Default | Meaning |
| --- | --- | --- |
| `IRONCLAD_RESTIC_BIN` | `restic` | Binary path. `.tools/restic` is auto-detected from the working directory. |
| `IRONCLAD_RESTIC_PROGRESS_FPS` | `0.5` | Progress event rate for `backup --json`. |

Each repository stores a credential reference, not a password:

- `password_file`: path to a regular file, mode `0600`, no symlink, non-empty,
  owned by the service user.
- `env_var`: name of an environment variable in the service environment.
- `password_command`: not supported in v1.0.0. The API and CLI refuse it.

If a password file is group- or world-readable, IRONCLAD refuses to use it and
health reports a critical credential finding.

## Scheduling

| Variable | Default | Meaning |
| --- | --- | --- |
The API and CLI accept `mode=user` or `mode=system` per request. IRONCLAD does
not run `sudo`; system scope assumes the process can write the unit directory.

Unit names: `ironclad-job-<first8>-<slug>.service` and `.timer`. IRONCLAD only
replaces files that start with `# Managed-By: IRONCLAD`. Foreign units are never
deleted. When systemd is unavailable, state is `MANUAL_ONLY` and jobs can still be
run by hand or by an external scheduler.

## Verification and retention defaults

| Variable | Default | Meaning |
| --- | --- | --- |
| `IRONCLAD_LOW_DISK_WARN_PCT` | `15` | Free space warning threshold. |
| `IRONCLAD_LOW_DISK_CRIT_PCT` | `5` | Free space critical threshold. |
| `IRONCLAD_LOW_INODE_WARN_PCT` | `10` | Free inode warning threshold. |
| `IRONCLAD_LOW_INODE_CRIT_PCT` | `3` | Free inode critical threshold. |
| `IRONCLAD_PREVIEW_TOKEN_TTL_SECONDS` | `900` | Restore and retention preview lifetime. |
| `IRONCLAD_SESSION_TTL_SECONDS` | `43200` | Session cookie lifetime. |
| `IRONCLAD_AUTH_MAX_FAILURES` | `8` | Failed logins per window before rate limiting. |
| `IRONCLAD_MAX_REQUEST_BYTES` | `1048576` | HTTP body limit. |
| `IRONCLAD_JOB_TIMEOUT_SECONDS` | `21600` | Hard timeout for a backup run. |
| `IRONCLAD_CHECK_TIMEOUT_SECONDS` | `21600` | Hard timeout for a check. |
| `IRONCLAD_RESTORE_TIMEOUT_SECONDS` | `21600` | Hard timeout for a restore. |
| `IRONCLAD_COMMAND_TIMEOUT_SECONDS` | `120` | Short restic commands. |
| `IRONCLAD_STALE_LOCK_WARN_SECONDS` | `21600` | Stale-lock warning threshold. |
| `IRONCLAD_STALE_LOCK_CRIT_SECONDS` | `86400` | Stale-lock critical threshold. |
| `IRONCLAD_TRUST_PROXY_HEADERS` | `false` | Trust `X-Forwarded-*` behind your proxy. |

Per-job values (RPO target, verification interval, drill interval, retention
policy) live in SQLite and are edited in the dashboard or with the CLI.

## Email notifications (optional)

| Variable | Default |
| --- | --- |
| `IRONCLAD_SMTP_ENABLED` | `false` |
| `IRONCLAD_SMTP_HOST` | unset |
| `IRONCLAD_SMTP_PORT` | `25` |
| `IRONCLAD_SMTP_STARTTLS` | `true` |
| `IRONCLAD_SMTP_FROM` | `ironclad@localhost` |
| `IRONCLAD_SMTP_TO` | unset |
| `IRONCLAD_SMTP_USERNAME` | unset |
| `IRONCLAD_SMTP_PASSWORD_ENV` | `IRONCLAD_SMTP_PASSWORD` |

The SMTP password is read from the named environment variable at send time. It is
never stored or returned by the API. In-app notifications always work.

## Environment file for systemd

The installed unit reads `-<config>/ironclad.env` if it exists. Keep it mode
`0600`:

```ini
IRONCLAD_RESTIC_BIN=/usr/local/bin/restic
IRONCLAD_SMTP_ENABLED=true
IRONCLAD_SMTP_HOST=smtp.example.net
IRONCLAD_SMTP_TO=ops@example.net
IRONCLAD_SMTP_PASSWORD=change-me
```
