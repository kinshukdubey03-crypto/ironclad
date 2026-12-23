"""Session, CSRF, origin and rate-limit behaviour."""

from __future__ import annotations

import time

import pytest

from ironclad.config import Settings
from ironclad.security.auth import AuthError, AuthManager, require_origin


def test_bootstrap_token_created_private_and_stable(settings: Settings) -> None:
    auth = AuthManager(settings)
    token = auth.ensure_bootstrap_token()
    assert len(token) >= 32
    assert settings.token_path.exists()
    assert (settings.token_path.stat().st_mode & 0o777) == 0o600
    assert auth.ensure_bootstrap_token() == token
    assert auth.verify_bootstrap_token(token)
    assert not auth.verify_bootstrap_token(token + "x")
    assert (settings.token_path.read_text(encoding="utf-8").strip()) == token


def test_session_lifecycle(settings: Settings) -> None:
    auth = AuthManager(settings)
    session = auth.issue_session()
    found = auth.verify_session(session.token)
    assert found is not None
    assert found.csrf == session.csrf
    auth.revoke(session.token)
    assert auth.verify_session(session.token) is None
    assert auth.verify_session("not-a-token") is None


def test_session_expiry(settings: Settings) -> None:
    auth = AuthManager(settings)
    session = auth.issue_session(ttl=-1)
    time.sleep(0.01)
    assert auth.verify_session(session.token) is None


def test_csrf_required(settings: Settings) -> None:
    auth = AuthManager(settings)
    session = auth.issue_session()
    assert not auth.verify_csrf(session.token, None)
    assert not auth.verify_csrf(session.token, "wrong")
    assert auth.verify_csrf(session.token, session.csrf)


def test_origin_rules() -> None:
    assert require_origin("http://127.0.0.1:8742", "127.0.0.1:8742")
    assert require_origin("https://localhost", "localhost:8742")
    assert not require_origin("https://evil.example", "127.0.0.1:8742")
    assert not require_origin(None, "127.0.0.1:8742")
    assert not require_origin("null", "127.0.0.1:8742")


def test_rate_limit_after_failures(settings: Settings) -> None:
    auth = AuthManager(settings)
    for _ in range(settings.auth_max_failures):
        auth.record_failure("127.0.0.1")
    with pytest.raises(AuthError):
        auth.check_rate_limit("127.0.0.1")
    auth.reset_failures("127.0.0.1")
    auth.check_rate_limit("127.0.0.1")
