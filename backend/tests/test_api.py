"""HTTP contract: auth, CSRF, errors, SPA and headers."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ironclad.api.app import create_app
from ironclad.config import Settings
from ironclad.services.context import AppContext
from ironclad.services.registry import Services


@pytest.fixture()
def client(context: AppContext, services: Services, settings: Settings, tmp_path: Path) -> TestClient:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><title>IRONCLAD</title>", encoding="utf-8")
    app = create_app(services=services, settings=settings, static_dir=dist)
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, context: AppContext) -> dict[str, str]:
    token = context.auth.ensure_bootstrap_token()
    response = client.post("/api/v1/auth/session", json={"token": token})
    assert response.status_code == 200, response.text
    body = response.json()
    client.cookies.set("ironclad_csrf", body["csrf_token"])
    return {"X-IRC-CSRF": body["csrf_token"], "Origin": "http://127.0.0.1:8742"}


def test_liveness_is_unauthenticated_and_minimal(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_unauthenticated_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/jobs")
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "UNAUTHORIZED"
    assert error["message"]
    assert error["request_id"]


def test_login_and_authenticated_read(client: TestClient, context: AppContext) -> None:
    headers = login(client, context)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["actor"] == "api_token"
    jobs = client.get("/api/v1/jobs")
    assert jobs.status_code == 200
    assert jobs.json() == []
    enabled = client.post("/api/v1/jobs/00000000-0000-0000-0000-000000000000/enable", headers=headers)
    assert enabled.status_code == 404
    assert enabled.json()["error"]["code"] == "NOT_FOUND"
    malformed = client.post("/api/v1/jobs/does-not-exist/enable", headers=headers)
    assert malformed.status_code == 422


def test_csrf_and_origin_enforced(client: TestClient, context: AppContext) -> None:
    headers = login(client, context)
    no_csrf = client.post("/api/v1/repositories", json={})
    assert no_csrf.status_code == 403
    assert no_csrf.json()["error"]["code"] in {"CSRF_REJECTED", "ORIGIN_REJECTED"}
    cross_origin = client.post(
        "/api/v1/repositories",
        headers={"X-IRC-CSRF": headers["X-IRC-CSRF"], "Origin": "https://evil.example"},
        json={},
    )
    assert cross_origin.status_code == 403
    assert cross_origin.json()["error"]["code"] == "ORIGIN_REJECTED"


def test_repository_and_job_flow(client: TestClient, context: AppContext, source_dir: Path) -> None:
    headers = login(client, context)
    password = source_dir.parent / "pass"
    password.write_text("api-test-passphrase\n", encoding="utf-8")
    password.chmod(0o600)
    repo = client.post(
        "/api/v1/repositories",
        headers=headers,
        json={
            "name": "api-repo",
            "location": str(source_dir.parent / "repo"),
            "credential_type": "password_file",
            "credential_ref": str(password),
            "initialize": False,
        },
    )
    assert repo.status_code == 201, repo.text
    repo_id = repo.json()["id"]
    assert repo.json()["credential_ref"].endswith("pass")
    job = client.post(
        "/api/v1/jobs",
        headers=headers,
        json={"name": "api-job", "repository_id": repo_id, "source_paths": [str(source_dir)]},
    )
    assert job.status_code == 201, job.text
    assert job.json()["verification_state"] == "UNVERIFIED"
    schedules = client.get("/api/v1/schedules")
    assert schedules.status_code == 200
    assert schedules.json()[0]["job_id"] == job.json()["id"]


def test_spa_fallback_and_unknown_api(client: TestClient) -> None:
    page = client.get("/jobs")
    assert page.status_code == 200
    assert "IRONCLAD" in page.text
    missing = client.get("/api/v1/nope")
    assert missing.status_code == 404
