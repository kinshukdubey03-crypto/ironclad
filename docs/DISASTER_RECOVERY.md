# Disaster recovery runbook

This runbook assumes the machine is lost. Your repository and its password must
exist somewhere else. If both lived only on the lost machine, stop and reassess:
no tool can recover them.

## 0. Calm checklist

- [ ] Find the repository copy and the restic password.
- [ ] Find the exact snapshot you need (`restic snapshots`).
- [ ] Get a working Linux machine with enough free space.
- [ ] Install restic 0.20.0 or newer.
- [ ] Restore to a scratch path first. Do not restore over a live system.

## 1. Install restic on a fresh machine

```bash
curl -fsSL -o restic.bz2 \
  https://github.com/restic/restic/releases/download/v0.20.0/restic_0.20.0_linux_amd64.bz2
bunzip2 -c restic.bz2 > /usr/local/bin/restic
chmod 0755 /usr/local/bin/restic
restic version
```

## 2. Open the repository without IRONCLAD

IRONCLAD adds no format. The repository is a standard restic repository.

```bash
export RESTIC_REPOSITORY=/mnt/backup/ironclad
printf '%s\n' 'your passphrase' > /tmp/restic-pass && chmod 600 /tmp/restic-pass
export RESTIC_PASSWORD_FILE=/tmp/restic-pass
restic snapshots
```

If this fails, the problem is the password, the path, or the repository itself.
IRONCLAD cannot help with a wrong password.

## 3. Choose the snapshot

```bash
restic snapshots --json | jq -r '.[] | [.short_id, .time, (.paths|join(","))] | @tsv'
```

Prefer a snapshot with a passing check or drill. IRONCLAD's assurance state is
stored in its own database, which may be gone. If you have an IRONCLAD report or
export, use it; otherwise run `restic check` before restoring.

```bash
restic check --read-data-subset=1/10
```

## 4. Restore to a scratch target

```bash
mkdir -p /mnt/restore
restic restore <short_id> --target /mnt/restore --verify
```

Expected layout: absolute source paths are recreated under the target, for
example `/mnt/restore/home/me/documents`.

## 5. Put data back

- Reinstall the operating system first.
- Recreate users and groups with the same IDs when permissions matter.
- Copy data back with `rsync -aHAX` to preserve ownership, ACLs and xattrs.
- Restore databases with their own tools, not by copying live files.
- Compare important files against known hashes.

## 6. Rebuild IRONCLAD (optional)

```bash
git clone https://github.com/kinshukdubey03-crypto/ironclad.git
cd ironclad
./scripts/install.sh
```

Create a new repository record pointing at the existing repository. Do not run
`init` on a repository that already exists. Probe it and run a restore drill.

## What IRONCLAD would have told you

- RPO: how much data you would lose at the time of failure.
- RTO: how long a measured restore took.
- Assurance: whether anyone had proven the last backup could be restored.

With the database gone, those facts are gone too. That is why restore drills and
reports should be stored away from the backup host. `ironclad report --kind status
--format md` writes a plain-text snapshot of the current state.

## Test the runbook

A runbook you have never run is a guess. Once a quarter:

1. Take a fresh backup.
2. Delete a scratch machine or use a spare.
3. Follow these steps with a real snapshot.
4. Time it and write the result down.
