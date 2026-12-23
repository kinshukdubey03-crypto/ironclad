# Troubleshooting

Start with `ironclad doctor --json` and `GET /api/v1/health`. Both report what
IRONCLAD can prove about its environment.

## The dashboard does not load

- Check the service: `systemctl --user status ironclad` or `systemctl status ironclad`.
- Check the API directly: `curl -s http://127.0.0.1:8742/api/v1/health/live`.
- If `/api/v1/health/live` works but `/` shows JSON or 404, the dashboard build is
  missing. Run `cd frontend && npm ci && npm run build`, then restart.
- The browser console may show a CSP violation. IRONCLAD serves its own scripts
  only; do not add remote scripts.

## "Missing command" or `--version` fails

Old builds had a Typer callback bug. Upgrade to v1.0.0 or newer. Global flags such
as `--json` work before or after the command.

## Login fails

- The token file must exist: `cat ~/.config/ironclad/api_token`. If it is missing,
  run `ironclad init-auth`.
- After too many failures the client is rate limited for five minutes. Wait.
- An expired session returns 401. Sign in again.
- A proxy that rewrites the host or origin can trigger `ORIGIN_REJECTED`. Keep the
  dashboard on the same origin and set `IRONCLAD_TRUST_PROXY_HEADERS` only when the
  proxy is trusted.

## Repository shows CRITICAL or MISSING

- Probe the repository from the Repositories page.
- Check the path: `ls -ld <location>`. For removable mounts, confirm the mount is
  present and the sentinel file exists.
- The password file must be mode `0600`, a regular file, not a symlink, and
  readable by the service user.
- `restic cat config` with the same credential proves restic can open it. Use the
  CLI with `RESTIC_PASSWORD_FILE` and do not paste the password into argv.

## "repository is already locked"

1. Open the Locks dialog and read the owner, host and time.
2. Check whether a run is active: `GET /api/v1/jobs/{id}/runs` or the dashboard.
3. Only after confirming that no run is active, unlock.

IRONCLAD never unlocks automatically and cancels a run by killing its process
group, then checking for locks again.

## Backup returns exit code 3 (partial)

Some files could not be read. Look at the run log for `error` events. Common
causes are root-owned files, vanished files and unreadable sockets. Add excludes
or fix permissions, then run again. The snapshot is kept but is not a valid RPO
point.

## Health says "No backup repositories configured" or "No backup jobs"

This is not a bug in health. An empty installation is not healthy. Add a repository
and a job, run a backup, then verify it.

## RTO shows INSUFFICIENT_DATA

There is no measured restore yet. Run a restore drill or a restore. RTO is never
estimated from a throughput constant.

## Scheduling shows MANUAL_ONLY or UNSUPPORTED

- systemd is missing or not running.
- User timers stopped after logout: `loginctl enable-linger "$USER"`.
- The unit is foreign. IRONCLAD refuses to modify units without
  `# Managed-By: IRONCLAD`.
- System scope needs write access to `/etc/systemd/system`; IRONCLAD does not run
  `sudo`.

## Missed run is true

The timer expected a trigger in the window and systemd reports none. Sync the
schedule, check `systemctl --user list-timers 'ironclad-*'`, then run the job
manually.

## Retention preview fails

- `keep_within` does not accept weeks (`7w`). Use `14d`.
- An all-zero policy is refused unless you pass `--allow-zero-keep`.
- A dry-run exit that is not 0 blocks apply. Read the error and fix the repository
  first.

## Restore preview warns about space

The preview compares required bytes with free space on the target filesystem.
Free space or restore a subset with include patterns. Do not continue if the
target would fill the disk.

## Server will not bind to a remote address

Loopback is the default. IRONCLAD refuses a non-loopback bind unless
`IRONCLAD_ALLOW_REMOTE_BIND=true` is set and a bootstrap token exists. Use a
reverse proxy with TLS. Do not expose the API directly.

## Database problems

- SQLite uses WAL. Never copy only `ironclad.db` while the service runs.
- `ironclad doctor` runs `PRAGMA quick_check` and reports the result.
- Startup reconciles runs that were interrupted by a crash and marks them
  `INTERRUPTED`, never `SUCCEEDED`.

## Collecting a report

```bash
ironclad doctor --json > doctor.json
ironclad status --json > status.json
journalctl --user -u ironclad -n 200 > journal.txt
```

Run logs are JSONL under the data directory. They are redacted at write time, but
review before sharing.
