# Development

## Toolchain

- Python 3.11+ (3.12 is what CI tests most).
- Node 22 for the dashboard.
- restic 0.20.0 for integration tests. Put it at `.tools/restic` or set
  `IRONCLAD_RESTIC_BIN`.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
(cd frontend && npm ci)
```

## Checks

```bash
ruff check backend/src backend/tests scripts
mypy
pytest                       # 54 tests, includes real-restic integration
pytest -m "not integration"  # fast unit/API tests
bandit -q -r backend/src
pip-audit --skip-editable
(cd frontend && npx tsc -b && npx eslint src --max-warnings 0 && npx vitest run && npm run build)
```

Playwright:

```bash
(cd frontend && npx playwright install chromium)
IRONCLAD_E2E_TOKEN=$(cat /tmp/ironclad-e2e/config/api_token) \
IRONCLAD_E2E_URL=http://127.0.0.1:8742 npx playwright test
```

Screenshots:

```bash
python -m http.server # not needed; the API serves the built dashboard
(cd frontend && node scripts/screenshots.mjs)
```

`backend/src/ironclad/webui` is the built dashboard copied into the package so a
wheel ships a working UI. Rebuild it with `npm run build` and copy `dist` there;
the release artifact is intentionally committed.

## Layout

```
backend/src/ironclad/   service, API, CLI
backend/tests/          pytest suite and integration tests
backend/migrations/     Alembic baseline
frontend/src/           React dashboard
frontend/e2e/           Playwright smoke tests
packaging/              systemd unit template
scripts/                installer, secret scan, OpenAPI export
docs/                   guides and screenshots
```

## Rules for this codebase

- No shell execution. Use `subprocess_runner.run` with an argument list.
- No secret in argv, SQLite, logs or API responses. Use the redactor and temporary
  password files.
- Do not claim success you have not observed. Health, RPO and RTO must say
  `UNKNOWN`/`INSUFFICIENT_DATA` when facts are missing.
- Destructive actions need preview, a token and (for overwrite/delete) a typed
  confirmation.
- Run `python scripts/check_secrets.py --history` before every commit.

## Database changes

1. Change `db/models.py`.
2. Add a migration under `backend/migrations/versions/`.
3. Test on a fresh database and on a copy of an existing one.
4. Keep the baseline revision `0001_initial` as the starting point.

## Adding an API route

1. Add the service method first, with audit recording where it changes state.
2. Add Pydantic request/response shapes in `api/schemas.py`.
3. Add the route in `api/routes/`.
4. Add tests for auth, CSRF, success and failure.
5. Regenerate `docs/openapi.json` with `python scripts/export_openapi.py`.

## Adding a health rule

Use the next free `H-0xx` id, give it a stable fingerprint, include evidence and a
recommended action, and add a test for the missing-fact case. Never emit a rule
when the data needed to decide it is absent.
