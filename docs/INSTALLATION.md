# Installation

## Requirements

- Linux (x86_64 or aarch64) with Python 3.11 or newer.
- restic 0.20.0 or newer. Older versions work with visible advisories.
- systemd for automatic schedules. Without systemd IRONCLAD reports `MANUAL_ONLY`.
- A mode-`0600` restic password file, or an environment variable whose name you
  give to IRONCLAD. The password itself never enters the database.

Install restic from your distribution or from the upstream release:

```bash
curl -fsSL -o restic.bz2 \
  https://github.com/restic/restic/releases/download/v0.20.0/restic_0.20.0_linux_amd64.bz2
bunzip2 -c restic.bz2 > ~/.local/bin/restic
chmod 0755 ~/.local/bin/restic
restic version
```

## Option A: install script

```bash
git clone https://github.com/kinshukdubey03-crypto/ironclad.git
cd ironclad
./scripts/install.sh                 # user install, ~/.local
# or
sudo ./scripts/install.sh --system   # /opt/ironclad, /var/lib/ironclad
```

The script creates a private virtualenv, installs the package, installs the
dashboard if `frontend/dist` exists, creates the bootstrap token, writes a
systemd unit and starts it. `NO_START=1` skips the start.

For a user service, enable lingering so timers keep running after logout:

```bash
loginctl enable-linger "$USER"
```

## Option B: from source (development)

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
cd frontend && npm ci && npm run build && cd ..
ironclad init-auth
ironclad serve
```

The API serves `frontend/dist` when it exists. Without a build, the API works and
the browser shows nothing useful.

## Option C: container

```bash
mkdir -p backups secrets
cp /path/to/restic-pass secrets/restic-pass   # chmod 600, mount read-only
docker compose up -d --build
docker compose exec ironclad ironclad init-auth
```

The compose file publishes the port on `127.0.0.1` only. The container binds
`0.0.0.0` inside its own namespace and sets `IRONCLAD_ALLOW_REMOTE_BIND=true`.
Do not publish that port on a public interface without TLS, a reverse proxy and a
review of [SECURITY.md](../SECURITY.md). systemd timers do not exist in the
container; scheduling reports `MANUAL_ONLY`.

## First run

```bash
ironclad doctor
ironclad init-auth            # prints the token once
printf 'a-long-passphrase\n' > ~/.restic-pass && chmod 600 ~/.restic-pass
ironclad repos add main --location /srv/backups/ironclad --credential-file ~/.restic-pass
ironclad jobs create documents --repo <repo-id> --path /home/me/documents
ironclad jobs run <job-id>
ironclad verify --repo <repo-id> --mode read_data_subset --subset 1/10
ironclad restore-test --repo <repo-id> --snapshot latest
ironclad serve
```

Open `http://127.0.0.1:8742` and sign in with the token.

## Where files go

| Item | User install | System install |
| --- | --- | --- |
| Token and session key | `~/.config/ironclad/` | `/etc/ironclad/` |
| SQLite database, logs, reports | `~/.local/share/ironclad/` | `/var/lib/ironclad/` |
| Locks | `$XDG_RUNTIME_DIR/ironclad/` | `/run/ironclad/` |
| Binary | `~/.local/bin/ironclad` | `/opt/ironclad/bin/ironclad` |

All three directories are created with mode `0700`.

## Upgrade

```bash
git pull
cd frontend && npm ci && npm run build && cd ..
pip install -e .
ironclad doctor
```

The database schema is versioned with Alembic. A fresh database is created from
the SQLAlchemy metadata and stamped with revision `0001_initial`.

## Uninstall

```bash
./scripts/uninstall.sh          # or --system
```

This removes binaries and units only. Configuration, data and restic
repositories stay on disk. Take a final backup first.
