# Backup guide

## Before the first backup

1. Restore is the goal, not backup. Decide the target time for RPO and how long a
   restore may take (RTO). Write both down.
2. Keep the restic password somewhere other than the machine that holds the
   repository. A backup you cannot decrypt is not a backup.
3. Keep a second copy. A local repository does not protect against disk loss,
   ransomware or a compromised host. Use an offline disk that you rotate, or an
   append-only remote that you control. IRONCLAD v1.0.0 manages only local
   repositories; replicate them with restic `copy` from a cron job if needed.
4. Confirm free space. A backup that fills the disk can break the system.

## Create a repository

```bash
printf 'long random passphrase\n' > ~/.restic-pass && chmod 600 ~/.restic-pass
ironclad repos add main --location /srv/backups/ironclad --credential-file ~/.restic-pass
```

With `--sentinel-required`, IRONCLAD refuses to use the repository unless
`.ironclad-repo-sentinel` exists in it. Use this for removable mounts so that an
unmounted path cannot receive a fresh empty repository.

## Create a job

```bash
ironclad jobs create documents \
  --repo <repo-id> \
  --path /home/me/documents \
  --path /home/me/projects \
  --exclude '*.tmp' \
  --exclude '.cache' \
  --schedule daily \
  --rpo-seconds 86400 \
  --verify-days 7 \
  --drill-days 30
```

One job should cover paths with the same retention needs. Separate jobs for
different data sets make retention safer.

## What to exclude

- Caches and temporary files: `~/.cache`, `node_modules`, `*.tmp`.
- Files that change constantly but are rebuilt: build outputs, virtualenvs.
- Databases must be dumped consistently first. A live SQLite file copied mid-write
  may be corrupt. Dump with the database's own tool into a staging directory, then
  back up the dump. IRONCLAD does not hook databases.

## Run and read the result

```bash
ironclad jobs run <job-id>
```

Exit codes: `0` success, `3` partial (some files unreadable), other values are
errors. A partial run stores a snapshot, but IRONCLAD marks it
`PARTIAL_SUCCESS` and does not count it as a recovery point.

Common partial causes: permission denied on root-owned files, files deleted while
being read, unreadable sockets. Fix permissions or excludes; do not ignore a
partial run for long.

## Verify

```bash
ironclad verify --repo <repo-id> --mode metadata
ironclad verify --repo <repo-id> --mode read_data_subset --subset 1/10
```

`metadata` checks structure. `read_data_subset` reads a deterministic fraction of
packs and catches bitrot. Run a full `read_data_full` occasionally, not every day.

## Prove restorability

```bash
ironclad restore-test --repo <repo-id> --snapshot latest
```

This restores into an isolated `0700` temporary directory, hashes file contents,
records mismatches and removes the directory in a `finally` block. A passing drill
is the only assurance level above `DATA_CHECKED`.

## Schedule

```bash
ironclad schedule install <job-id> --mode user
loginctl enable-linger "$USER"
ironclad schedule status
```

If systemd is missing, `schedule status` shows `MANUAL_ONLY`. Run jobs from cron or
a timer you manage and check `ironclad status` regularly.

## Retention

Preview first:

```bash
ironclad retention preview --repo <repo-id> --job <job-id> \
  --keep-last 3 --keep-daily 7 --keep-weekly 4 --keep-monthly 12
```

Apply with the token from the preview, after reading the removed list:

```bash
ironclad retention apply --repo <repo-id> --job <job-id> --token <token> \
  --keep-last 3 --keep-daily 7 --keep-weekly 4 --keep-monthly 12
```

Retention is scoped by the job's restic tag and grouped by paths and tags.
An all-zero policy is refused unless you pass `--allow-zero-keep` explicitly.
`prune` is a separate step with its own confirmation.

## A backup is not done until

- the run status is `SUCCEEDED`,
- a check has passed within your interval,
- a restore drill has passed within your interval,
- you know where the second copy is and when it was last tested.
