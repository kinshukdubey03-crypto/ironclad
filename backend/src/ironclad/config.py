"""Application settings, XDG paths and permission-safe directory creation."""

from __future__ import annotations

import os
import stat
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_APP_DIR = "ironclad"


class PathPermissionError(RuntimeError):
    """A directory or file has permissions that are unsafe for IRONCLAD."""


def _xdg(env: str, fallback: Path) -> Path:
    value = os.environ.get(env)
    return Path(value) if value else fallback


def default_config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", Path.home() / ".config") / DEFAULT_APP_DIR


def default_data_dir() -> Path:
    return _xdg("XDG_DATA_HOME", Path.home() / ".local" / "share") / DEFAULT_APP_DIR


def default_runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base:
        return Path(base) / DEFAULT_APP_DIR
    return default_data_dir() / "run"


class Settings(BaseSettings):
    """Runtime configuration. Every field can be set with ``IRONCLAD_*`` env vars."""

    model_config = SettingsConfigDict(
        env_prefix="IRONCLAD_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "IRONCLAD"
    environment: str = "production"

    config_dir: Path = Field(default_factory=default_config_dir)
    data_dir: Path = Field(default_factory=default_data_dir)
    runtime_dir: Path = Field(default_factory=default_runtime_dir)

    host: str = "127.0.0.1"
    port: int = 8742
    allow_remote_bind: bool = False
    trust_proxy_headers: bool = False

    database_url: str = ""
    restic_bin: str = "restic"
    restic_progress_fps: float = 0.5

    session_ttl_seconds: int = 12 * 60 * 60
    preview_token_ttl_seconds: int = 15 * 60
    auth_max_failures: int = 8
    auth_failure_window_seconds: int = 300
    max_request_bytes: int = 1_048_576

    job_timeout_seconds: int = 6 * 60 * 60
    check_timeout_seconds: int = 6 * 60 * 60
    restore_timeout_seconds: int = 6 * 60 * 60
    command_timeout_seconds: int = 120

    log_level: str = "INFO"
    smtp_enabled: bool = False
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 25
    smtp_starttls: bool = True
    smtp_from: str = "ironclad@localhost"
    smtp_to: str = ""
    smtp_username: str = ""
    smtp_password_env: str = "IRONCLAD_SMTP_PASSWORD"  # noqa: S105 - variable name, not a secret

    low_disk_warn_pct: float = 15.0
    low_disk_crit_pct: float = 5.0
    low_inode_warn_pct: float = 10.0
    low_inode_crit_pct: float = 3.0
    stale_lock_warn_seconds: int = 6 * 60 * 60
    stale_lock_crit_seconds: int = 24 * 60 * 60

    @field_validator("port")
    @classmethod
    def _valid_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("port must be between 1 and 65535")
        return value

    @field_validator("restic_progress_fps")
    @classmethod
    def _valid_fps(cls, value: float) -> float:
        if value <= 0 or value > 60:
            raise ValueError("restic_progress_fps must be in (0, 60]")
        return value

    @property
    def db_path(self) -> Path:
        return self.data_dir / "ironclad.db"

    @property
    def effective_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite+pysqlite:///{self.db_path}"

    @property
    def log_dir(self) -> Path:
        return self.runtime_dir / "logs"

    @property
    def lock_dir(self) -> Path:
        return self.runtime_dir / "locks"

    @property
    def report_dir(self) -> Path:
        return self.data_dir / "reports"

    @property
    def scratch_dir(self) -> Path:
        return self.data_dir / "scratch"

    @property
    def token_path(self) -> Path:
        return self.config_dir / "api_token"

    @property
    def secret_key_path(self) -> Path:
        return self.config_dir / "session.key"

    @property
    def is_loopback(self) -> bool:
        return self.host in {"127.0.0.1", "::1", "localhost"}

    def validate_bind(self) -> None:
        if not self.is_loopback and not self.allow_remote_bind:
            raise PathPermissionError(
                "Refusing to bind to a non-loopback address without "
                "--allow-remote-bind. Set IRONCLAD_ALLOW_REMOTE_BIND=true."
            )
        if not self.is_loopback and not self.token_path.exists():
            raise PathPermissionError(
                "Remote bind requires a bootstrap token. Run `ironclad init-auth` first."
            )


def ensure_private_dir(path: Path) -> Path:
    """Create ``path`` with mode 0700 and refuse to continue if it is unsafe."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    st = path.stat()
    if not stat.S_ISDIR(st.st_mode):
        raise PathPermissionError(f"{path} is not a directory")
    if st.st_mode & 0o077:
        try:
            path.chmod(0o700)
        except OSError as exc:  # pragma: no cover - unusual filesystems
            raise PathPermissionError(f"cannot restrict permissions on {path}: {exc}") from exc
    return path


def prepare_runtime_dirs(settings: Settings) -> None:
    for directory in (
        settings.config_dir,
        settings.data_dir,
        settings.runtime_dir,
        settings.log_dir,
        settings.lock_dir,
        settings.report_dir,
        settings.scratch_dir,
    ):
        ensure_private_dir(directory)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
