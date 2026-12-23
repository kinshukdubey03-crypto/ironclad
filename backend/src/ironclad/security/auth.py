"""Constant-time token authentication, sessions, CSRF and failure rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

from ironclad.config import Settings
from ironclad.security.secrets import (
    constant_time_equals,
    hash_token,
    redactor,
    write_private_file,
)

TOKEN_BYTES = 32
SESSION_PREFIX = "irc1"
COOKIE_NAME = "ironclad_session"
CSRF_HEADER = "X-IRC-CSRF"
CSRF_COOKIE = "ironclad_csrf"


class AuthError(RuntimeError):
    """Authentication or CSRF validation failed."""


@dataclass(frozen=True)
class SessionInfo:
    token: str
    csrf: str
    expires_at: int


class RateLimiter:
    """Sliding-window failure limiter keyed by client identifier."""

    def __init__(self, max_failures: int, window_seconds: int) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._events[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        return bucket

    def allow(self, key: str) -> bool:
        with self._lock:
            now = time.monotonic()
            bucket = self._prune(key, now)
            return len(bucket) < self.max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def retry_after(self, key: str) -> int:
        with self._lock:
            now = time.monotonic()
            bucket = self._prune(key, now)
            if len(bucket) < self.max_failures:
                return 0
            return max(1, int(self.window_seconds - (now - bucket[0])))


class AuthManager:
    """Owns the bootstrap token, signed sessions and CSRF values."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._limiter = RateLimiter(
            settings.auth_max_failures, settings.auth_failure_window_seconds
        )
        self._revoked: set[str] = set()
        self._lock = threading.Lock()

    # -- bootstrap token -------------------------------------------------
    def ensure_bootstrap_token(self) -> str:
        path = self.settings.token_path
        if path.exists():
            self._enforce_token_permissions(path)
            return path.read_text(encoding="utf-8").strip()
        token = secrets.token_urlsafe(TOKEN_BYTES)
        write_private_file(path, token + "\n")
        redactor.register(token)
        return token

    def bootstrap_token_exists(self) -> bool:
        return self.settings.token_path.exists()

    @staticmethod
    def _enforce_token_permissions(path: Path) -> None:
        mode = path.stat().st_mode & 0o777
        if mode & 0o077:
            path.chmod(0o600)

    def verify_bootstrap_token(self, token: str) -> bool:
        path = self.settings.token_path
        if not path.exists() or not token:
            return False
        expected = path.read_text(encoding="utf-8").strip()
        redactor.register(expected)
        return constant_time_equals(expected, token)

    # -- session key -----------------------------------------------------
    def _session_key(self) -> bytes:
        path = self.settings.secret_key_path
        if not path.exists():
            key = secrets.token_bytes(32)
            write_private_file(path, base64.urlsafe_b64encode(key).decode("ascii") + "\n")
            return key
        raw = path.read_text(encoding="utf-8").strip()
        return base64.urlsafe_b64decode(raw.encode("ascii"))

    def _sign(self, payload: bytes) -> str:
        return hmac.new(self._session_key(), payload, hashlib.sha256).hexdigest()

    def issue_session(self, ttl: int | None = None) -> SessionInfo:
        ttl = ttl or self.settings.session_ttl_seconds
        expires = int(time.time()) + ttl
        nonce = secrets.token_urlsafe(18)
        payload = json.dumps({"exp": expires, "nonce": nonce}, separators=(",", ":"))
        encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")
        signature = self._sign(encoded.encode("ascii"))
        token = f"{SESSION_PREFIX}.{encoded}.{signature}"
        csrf = self.csrf_for(token)
        redactor.register(token)
        return SessionInfo(token=token, csrf=csrf, expires_at=expires)

    def csrf_for(self, token: str) -> str:
        return hmac.new(self._session_key(), b"csrf:" + token.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify_session(self, token: str | None) -> SessionInfo | None:
        if not token:
            return None
        with self._lock:
            if hash_token(token) in self._revoked:
                return None
        parts = token.split(".")
        if len(parts) != 3 or parts[0] != SESSION_PREFIX:
            return None
        encoded, signature = parts[1], parts[2]
        if not constant_time_equals(self._sign(encoded.encode("ascii")), signature):
            return None
        try:
            padding = "=" * (-len(encoded) % 4)
            payload = json.loads(base64.urlsafe_b64decode(encoded + padding))
            expires = int(payload["exp"])
        except (ValueError, KeyError, TypeError):
            return None
        if expires < int(time.time()):
            return None
        return SessionInfo(token=token, csrf=self.csrf_for(token), expires_at=expires)

    def verify_csrf(self, token: str | None, provided: str | None) -> bool:
        if not token or not provided:
            return False
        return constant_time_equals(self.csrf_for(token), provided)

    def revoke(self, token: str) -> None:
        with self._lock:
            self._revoked.add(hash_token(token))

    # -- failure limiting ------------------------------------------------
    def check_rate_limit(self, client: str) -> None:
        if not self._limiter.allow(client):
            wait = self._limiter.retry_after(client)
            raise AuthError(f"too many authentication failures; retry in {wait}s")

    def record_failure(self, client: str) -> None:
        self._limiter.record_failure(client)

    def reset_failures(self, client: str) -> None:
        self._limiter.reset(client)


def bearer_from_header(value: str | None) -> str | None:
    if not value:
        return None
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def require_origin(origin: str | None, host_header: str | None) -> bool:
    """Same-origin check for cookie-authenticated mutations."""
    if not origin:
        return False
    try:
        from urllib.parse import urlparse

        parsed = urlparse(origin)
    except ValueError:
        return False
    if not parsed.netloc:
        return False
    if host_header and parsed.netloc.lower() == host_header.lower():
        return True
    return parsed.hostname in {"127.0.0.1", "localhost", "::1"}
