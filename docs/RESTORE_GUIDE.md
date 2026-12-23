# Restore guide

## Pick the right tool

| Situation | Use |
| --- | --- |
| One file or folder, explored first | Dashboard Restore Center, or `restore preview`/`execute`. |
| Whole machine lost | [DISASTER_RECOVERY.md](DISASTER_RECOVERY.md) with the restic CLI. |
| Proving a snapshot works | Restore drill on the Verification page. |
| Suspected corruption | `ironclad verify --mode read_data_subset` before restoring. |

## Guided restore

### 1. Preview

The preview scans snapshot metadata and the target filesystem:

- number of matched entries,
- conflicts and a sample of them,
- bytes required and free space,
- warnings about the target.

It writes a `PREVIEWED` operation and returns a single-use token that expires
after 15 minutes.

### 2. Review

- `--overwrite never` is the default. Existing files are left alone.
- `if-changed`, `if-newer` and `always` need a typed confirmation.
- Delete extraneous files needs at least one include or exclude pattern. An
  unscoped delete is refused.
- The target must be absolute, must not be a protected system path and must not be
  inside the repository.

### 3. Execute

Execution takes the repository lock, restores, optionally runs `restic restore`
with verification, records files and bytes, rechecks free space and produces a
recovery report. A failure leaves a recorded operation with the error message.

### 4. Report

`GET /restores/{id}/report?format=html` (or the CLI) produces a report with the
operation id, snapshot, target, counts, verification result and duration. HTML
content is escaped.

## CLI example

```bash
ironclad restore preview --repo <repo> --snapshot <snap> --target /srv/restore-test
ironclad restore execute --operation <id> --token <token>
```

For an overwrite restore, add `--overwrite always --typed-target /srv/restore-test`.

## Partial restore from the restic CLI

If IRONCLAD is unavailable:

```bash
export RESTIC_REPOSITORY=/srv/backups/ironclad
export RESTIC_PASSWORD_FILE=$HOME/.restic-pass
restic snapshots
restic restore latest --target /tmp/restore --include /home/me/documents/report.txt
```

The temporary password file route avoids putting the password in your shell
history. Delete the restored scratch copy when you are done.

## Common restore failures

| Symptom | Cause | Fix |
| --- | --- | --- |
| `wrong password` | Credential file changed | Restore the correct password file from your password store. |
| `repository is already locked` | Another run or a stale lock | Check the Locks dialog, confirm no run is active, then unlock. |
| `target is blocked` | System path or repository path | Choose a different target, for example `/srv/restore-test`. |
| `typed confirmation required` | Overwrite or delete selected | Type the exact target path. |
| `not enough free space` | Preview check | Free space or restore a subset. |
| Permission denied | Running user cannot write the target | Choose a writable directory or run as the right user. |

## After a restore

1. Open the files. Check size and a hash for important data.
2. For databases, start the service against the restored copy and run integrity
   checks provided by that service.
3. Keep the restored copy separate from production until you finish checking.
4. Record the drill result. If it failed, fix the cause before the next backup
   window.
