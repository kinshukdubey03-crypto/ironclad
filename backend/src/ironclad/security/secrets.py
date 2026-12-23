"""Secret redaction, credential file validation and token hashing."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import stat
from pathlib import Path
from typing import Any

# Patterns that are always redacted, independent of registered values.
DEFAULT_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)(restic_password(?:[a-z_]*)?\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(authorization:\s*bearer\s+)\S+"),
    re.compile(r"(?i)(cookie:\s*)\S+"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)(--password-file[= ])(\S+)"),
    re.compile(r"(?i)(password\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(\b(?:token|passphrase|secret|api[_-]?key)\s*[=:]\s*)\S+"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://)[^/\s@]+@"),
)

REDACTED = "[REDACTED]"
MIN_SECRET_LENGTH = 4


class CredentialError(RuntimeError):
    """A credential reference is missing, unsafe or unusable."""

    def __init__(self, message: str, *, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


class Redactor:
    """Registry of live secret values plus pattern-based scrubbing."""

    def __init__(self) -> None:
        self._secrets: set[str] = set()
        self._patterns = list(DEFAULT_PATTERNS)

    def register(self, value: str | None) -> None:
        if value and len(value) >= MIN_SECRET_LENGTH:
            self._secrets.add(value)
            self._secrets.add(value.strip())

    def forget(self, value: str | None) -> None:
        if value:
            self._secrets.discard(value)
            self._secrets.discard(value.strip())

    def redact(self, text: str | None) -> str:
        if not text:
            return "" if text is None else text
        result = text
        # Longest first so a substring cannot leave a partial secret behind.
        for secret in sorted(self._secrets, key=len, reverse=True):
            if secret and secret in result:
                result = result.replace(secret, REDACTED)
        for pattern in self._patterns:
            if pattern.groups:
                result = pattern.sub(lambda m: m.group(1) + REDACTED, result)
            else:
                result = pattern.sub(REDACTED, result)
        return result

    def redact_obj(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact(value)
        if isinstance(value, dict):
            return {self.redact(str(k)): self.redact_obj(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.redact_obj(v) for v in value]
        return value


redactor = Redactor()


def mask(value: str | None, keep: int = 4) -> str:
    """Describe a secret without revealing it."""
    if not value:
        return ""
    if len(value) <= keep:
        return "*" * len(value)
    return value[:keep] + "*" * (len(value) - keep)


def validate_password_file(path: Path, *, allowed_owner_uids: tuple[int, ...] | None = None) -> Path:
    """Return a canonical password file path or raise :class:`CredentialError`."""
    raw = Path(path)
    if not raw.is_absolute():
        raise CredentialError(
            f"password file path must be absolute: {raw}",
            hint="Use an absolute path such as /etc/ironclad/restic-password.",
        )
    try:
        # O_NOFOLLOW refuses symlinked credential files.
        fd = os.open(raw, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError as exc:
        raise CredentialError(f"password file does not exist: {raw}") from exc
    except OSError as exc:
        raise CredentialError(
            f"cannot open password file {raw}: {exc.strerror}",
            hint="Credential files must be regular files, not symlinks.",
        ) from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise CredentialError(
                f"password file is not a regular file: {raw}",
                hint="Use a regular file created with umask 077.",
            )
        if st.st_mode & 0o077:
            raise CredentialError(
                f"password file permissions are too open (mode {oct(st.st_mode & 0o777)}): {raw}",
                hint=f"Run: chmod 600 {raw}",
            )
        owners = allowed_owner_uids if allowed_owner_uids is not None else (os.geteuid(),)
        if st.st_uid not in owners and 0 not in owners and os.geteuid() != 0:
            raise CredentialError(
                f"password file owner uid {st.st_uid} is not allowed: {raw}",
                hint=f"Run: chown {os.geteuid()} {raw}",
            )
        if st.st_size == 0:
            raise CredentialError(f"password file is empty: {raw}")
    finally:
        os.close(fd)
    return raw.resolve()


def read_password_file(path: Path) -> str:
    validated = validate_password_file(path)
    value = validated.read_text(encoding="utf-8").strip()
    if not value:
        raise CredentialError(f"password file is empty: {validated}")
    redactor.register(value)
    return value


def resolve_credential(
    credential_type: str,
    credential_ref: str,
    *,
    environ: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Return ``(password, description)`` for internal engine use only.

    The returned password must never be logged, stored or returned by the API.
    ``password_command`` is rejected in v1.0.0.
    """
    env = environ if environ is not None else dict(os.environ)
    if credential_type == "password_file":
        value = read_password_file(Path(credential_ref))
        return value, f"password_file:{credential_ref}"
    if credential_type == "env_var":
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", credential_ref):
            raise CredentialError(f"invalid environment variable name: {credential_ref!r}")
        value = env.get(credential_ref, "")
        if not value:
            raise CredentialError(
                f"environment variable {credential_ref} is not set",
                hint=f"Export {credential_ref} for the IRONCLAD service before starting it.",
            )
        redactor.register(value)
        return value, f"env_var:{credential_ref}"
    if credential_type == "password_command":
        raise CredentialError(
            "password_command credentials are not supported in v1.0.0",
            hint="Use a mode 0600 password file or an environment variable instead.",
        )
    raise CredentialError(f"unsupported credential type: {credential_type!r}")


def write_private_file(path: Path, content: str, *, mode: int = 0o600) -> None:
    """Atomically write a file readable only by the owner."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))
