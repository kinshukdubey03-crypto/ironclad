"""Environment, security and capability diagnostics."""

from __future__ import annotations

import os
import shutil
import sqlite3
import stat
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.engines.base import EngineError
from ironclad.services.repositories import RepositoryService

OK = "OK"
WARN = "WARN"
FAIL = "FAIL"


def _check(check_id: str, status: str, detail: str, hint: str = "") -> dict[str, str]:
    return {"id": check_id, "status": status, "detail": detail, "hint": hint}


class DoctorService:
    def __init__(
        self,
        settings: Settings,
        factory: sessionmaker[Session],
        repositories: RepositoryService,
    ) -> None:
        self.settings = settings
        self.factory = factory
        self.repositories = repositories

    def run(self) -> dict[str, Any]:
        checks = [
            self._python(),
            self._restic(),
            self._database(),
            self._paths(),
            self._token(),
            self._systemd(),
            self._smtp(),
        ]
        failures = sum(1 for c in checks if c["status"] == FAIL)
        warnings = sum(1 for c in checks if c["status"] == WARN)
        return {
            "status": "FAIL" if failures else ("WARN" if warnings else OK),
            "failures": failures,
            "warnings": warnings,
            "checks": checks,
        }

    def _python(self) -> dict[str, str]:
        return _check("python", OK, f"Python {sys.version.split()[0]}")

    def _restic(self) -> dict[str, str]:
        try:
            caps = self.repositories.capabilities()
        except EngineError as exc:
            return _check("restic", FAIL, str(exc), "Install restic 0.20.0 or newer.")
        status = WARN if caps.advisories else OK
        detail = f"{caps.version.raw}"
        if caps.advisories:
            detail += " — " + " ".join(caps.advisories)
        return _check("restic", status, detail, "Upgrade to restic 0.20.0+." if caps.advisories else "")

    def _database(self) -> dict[str, str]:
        try:
            with self.factory() as session:
                result = session.execute(text("PRAGMA quick_check")).fetchall()
            problems = [row[0] for row in result if row[0] != "ok"]
            if problems:
                return _check("database", FAIL, "; ".join(map(str, problems)), "Restore a backup of the database.")
            path = self.settings.db_path
            mode = oct(path.stat().st_mode & 0o777) if path.exists() else "missing"
            return _check("database", OK, f"SQLite {sqlite3.sqlite_version}; {path} mode {mode}")
        except Exception as exc:
            return _check("database", FAIL, str(exc), "Check database file permissions and integrity.")

    def _paths(self) -> dict[str, str]:
        problems: list[str] = []
        for directory in (
            self.settings.config_dir,
            self.settings.data_dir,
            self.settings.runtime_dir,
            self.settings.log_dir,
            self.settings.lock_dir,
        ):
            if not directory.exists():
                problems.append(f"{directory} missing")
                continue
            mode = directory.stat().st_mode & 0o777
            if mode & 0o077:
                problems.append(f"{directory} mode {oct(mode)}")
        if problems:
            return _check("paths", WARN, "; ".join(problems), "Run chmod 700 on these directories.")
        return _check("paths", OK, "configuration, data, runtime and log directories are 0700")

    def _token(self) -> dict[str, str]:
        path = self.settings.token_path
        if not path.exists():
            return _check("auth_token", WARN, "no bootstrap token yet", "Run `ironclad init-auth`.")
        mode = path.stat().st_mode & 0o777
        if mode & 0o077:
            return _check("auth_token", FAIL, f"{path} mode {oct(mode)}", f"chmod 600 {path}")
        return _check("auth_token", OK, f"{path} mode {oct(mode)}")

    def _systemd(self) -> dict[str, str]:
        if not shutil.which("systemctl"):
            return _check("systemd", WARN, "systemctl not found; schedules are MANUAL_ONLY")
        busy = os.environ.get("DBUS_SESSION_BUS_ADDRESS") or Path(f"/run/user/{os.getuid()}/bus").exists()
        if not busy:
            return _check(
                "systemd",
                WARN,
                "no user systemd bus detected; schedules will be MANUAL_ONLY",
                "Enable lingering with `loginctl enable-linger $USER`.",
            )
        return _check("systemd", OK, "user systemd bus detected")

    def _smtp(self) -> dict[str, str]:
        if not self.settings.smtp_enabled:
            return _check("smtp", OK, "SMTP disabled (in-app and JSONL only)")
        if not self.settings.smtp_to:
            return _check("smtp", WARN, "SMTP enabled but smtp_to is empty")
        return _check("smtp", OK, f"SMTP configured at {self.settings.smtp_host}:{self.settings.smtp_port}")

    def _repo_checks(self) -> list[dict[str, str]]:
        session = self.factory()
        try:
            from ironclad.db.models import Repository

            checks = []
            for repo in session.query(Repository).all():
                path = Path(repo.location)
                if not path.exists():
                    checks.append(_check(f"repo:{repo.id}", FAIL, f"{repo.name}: {path} missing"))
                elif repo.credential_type == "password_file":
                    cred_path = Path(repo.credential_ref)
                    mode = stat.S_IMODE(cred_path.stat().st_mode) if cred_path.exists() else 0
                    if mode & 0o077:
                        checks.append(_check(f"repo:{repo.id}", FAIL, f"{repo.name}: credential mode {oct(mode)}"))
            return checks
        finally:
            session.close()
