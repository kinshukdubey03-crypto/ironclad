"""Secrets, redaction and credential handling."""

from __future__ import annotations

from pathlib import Path

import pytest

from ironclad.security.secrets import (
    CredentialError,
    Redactor,
    constant_time_equals,
    hash_token,
    read_password_file,
    resolve_credential,
    validate_password_file,
    write_private_file,
)


def test_password_file_mode_enforced(tmp_path: Path) -> None:
    path = tmp_path / "pass"
    path.write_text("secret-value\n", encoding="utf-8")
    path.chmod(0o644)
    with pytest.raises(CredentialError):
        validate_password_file(path)
    path.chmod(0o600)
    assert validate_password_file(path) == path
    assert read_password_file(path) == "secret-value"


def test_password_file_rejects_symlink_and_empty(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.write_text("x\n", encoding="utf-8")
    real.chmod(0o600)
    link = tmp_path / "link"
    link.symlink_to(real)
    with pytest.raises(CredentialError):
        validate_password_file(link)
    empty = tmp_path / "empty"
    empty.write_text("", encoding="utf-8")
    empty.chmod(0o600)
    with pytest.raises(CredentialError):
        read_password_file(empty)


def test_env_credential_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IRONCLAD_TEST_PASSWORD", "env-secret")
    password, description = resolve_credential("env_var", "IRONCLAD_TEST_PASSWORD")
    assert password == "env-secret"
    assert description == "env_var:IRONCLAD_TEST_PASSWORD"
    with pytest.raises(CredentialError):
        resolve_credential("env_var", "IRONCLAD_MISSING_VARIABLE")
    with pytest.raises(CredentialError):
        resolve_credential("password_command", "cat /etc/shadow")


def test_redactor_removes_known_and_shaped_secrets() -> None:
    redactor = Redactor()
    redactor.register("super-secret-passphrase")
    text = (
        "using password super-secret-passphrase for repo "
        "token=abc123def456 s3cr3t://user:pass@example.com "
        "Authorization: Bearer abcdefghijklmnop"
    )
    cleaned = redactor.redact(text)
    assert "super-secret-passphrase" not in cleaned
    assert "abc123def456" not in cleaned
    assert "abcdefghijklmnop" not in cleaned
    assert "user:pass@" not in cleaned
    assert "[REDACTED" in cleaned


def test_token_hashing_is_not_plaintext() -> None:
    token = "a" * 64
    digest = hash_token(token)
    assert token not in digest
    assert digest == hash_token(token)
    assert len(digest) == 64


def test_constant_time_equals() -> None:
    assert constant_time_equals("abc", "abc")
    assert not constant_time_equals("abc", "abd")
    assert not constant_time_equals("abc", "abcd")


def test_write_private_file_sets_mode(tmp_path: Path) -> None:
    target = tmp_path / "state" / "file"
    write_private_file(target, "content")
    assert target.read_text(encoding="utf-8") == "content"
    assert (target.stat().st_mode & 0o777) == 0o600
