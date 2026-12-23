"""Health and RPO/RTO must not invent facts."""

from __future__ import annotations

from pathlib import Path

from ironclad.services.registry import Services


def test_health_without_repositories_is_unknown(services: Services) -> None:
    result = services.health.evaluate(persist=False, notify=False)
    assert result["status"] == "WARNING"
    assert isinstance(result["findings"], list)
    rule_ids = {finding["rule_id"] for finding in result["findings"]}
    assert "H-014" in rule_ids
    titles = {finding["title"] for finding in result["findings"]}
    assert "No backup repositories configured" in titles
    for finding in result["findings"]:
        assert finding["severity"] in {"INFO", "WARNING", "CRITICAL"}
        assert finding["recommended_action"]


def test_health_deduplicates_on_repeated_evaluation(services: Services) -> None:
    services.health.evaluate(persist=True, notify=True)
    first = services.health.evaluate(persist=True, notify=True)
    second = services.health.evaluate(persist=True, notify=True)
    fingerprints = [finding["fingerprint"] for finding in second["findings"]]
    assert len(fingerprints) == len(set(fingerprints))
    assert len(second["findings"]) == len(first["findings"])


def test_rpo_unknown_without_backup(services: Services, source_dir: Path) -> None:
    repo = services.repositories.create(
        name="rpo-repo",
        location=str(source_dir.parent / "repo"),
        credential_type="password_file",
        credential_ref=str(_password(services, source_dir)),
        initialize=False,
        actor="test",
    )
    job = services.jobs.create(
        name="rpo-job",
        repository_id=repo.id,
        source_paths=[str(source_dir)],
        rpo_target_seconds=86400,
        actor="test",
    )
    rpo = services.intelligence.rpo(job.id)
    assert rpo["value"] is None
    assert rpo["status"] == "UNKNOWN"
    assert rpo["data_source"] == "no full backup recorded"


def test_rto_insufficient_without_samples(services: Services) -> None:
    rto = services.intelligence.rto()
    assert rto["status"] == "INSUFFICIENT_DATA"
    assert rto["value"] is None
    assert rto["sample_count"] == 0


def _password(services: Services, source_dir: Path) -> Path:
    path = source_dir.parent / "pass"
    path.write_text("test-passphrase\n", encoding="utf-8")
    path.chmod(0o600)
    return path
