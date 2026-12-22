# IRONCLAD build state

Live checklist. Each entry records the exact command and observed result.

Repo: `kinshukdubey03-crypto/ironclad` (private WIP until Phase 12)
Environment: Arch Linux, kernel 7.2.11, x86_64, Python 3.14.9, Node 22.14.0,
restic 0.20.0 (`.tools/restic`, downloaded from the official release),
Docker daemon available, systemd user bus running.

## Phase checklist

- [x] Phase 0 — Environment probe
  - `python3 --version` → 3.14.9; `node --version` → v22.14.0
  - `restic version` → restic 0.20.0
  - `gh auth status` → logged in as kinshukdubey03-crypto
  - `systemctl --user is-system-running` → running
- [ ] Phase 1 — Inspection, control files, private repo
- [ ] Phase 2 — Foundations
- [ ] Phase 3 — restic engine and backup services
- [ ] Phase 4 — Verification and restore
- [ ] Phase 5 — Scheduling, retention, storage
- [ ] Phase 6 — Intelligence, health, notifications, reports
- [ ] Phase 7 — CLI and API
- [ ] Phase 8 — Web dashboard
- [ ] Phase 9 — Security audit and test matrix
- [ ] Phase 10 — Packaging, installer, Docker, CI
- [ ] Phase 11 — Documentation and screenshots
- [ ] Phase 12 — Publish, CI watch, release

## Limitations observed

- No Chromium in the environment; Playwright screenshots require a browser
  download. CI installs Chromium; local screenshot capture is attempted only
  after `npx playwright install chromium` succeeds.
- Docker daemon is available locally; image build is attempted in Phase 10.
