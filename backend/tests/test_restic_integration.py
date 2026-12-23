"""End-to-end flow against a real restic binary."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import make_job, make_repository
from ironclad.services.registry import Services

pytestmark = pytest.mark.integration


@pytest.fixture()
def services_with_restic(services: Services, monkeypatch: pytest.MonkeyPatch, restic_bin: str) -> Services:
    monkeypatch.setattr(services.context.settings, "restic_bin", restic_bin, raising=False)
    return services


def test_backup_verify_drill_and_restore(
    services_with_restic: Services,
    tmp_path: Path,
    password_file: Path,
    source_dir: Path,
) -> None:
    services = services_with_restic
    repo = make_repository(services, tmp_path, password_file)
    assert repo.availability_state == "AVAILABLE"
    assert repo.is_initialized

    job = make_job(services, repo.id, source_dir)
    run = services.backups.run_now(job.id, trigger="cli", actor="test")
    assert run.status == "SUCCEEDED", run.error_message
    assert run.snapshot_id
    assert run.total_files_processed is not None and run.total_files_processed >= 2

    snapshots = services.snapshots.list_for_repo(repo.id, job_id=job.id)
    assert len(snapshots) == 1
    assert snapshots[0]["assurance"] in {"BACKUP_ONLY", "STRUCTURE_CHECKED"}

    check = services.verification.run_check(repo_id=repo.id, mode="metadata", job_id=job.id, actor="test")
    assert check.status == "PASSED"

    drill = services.verification.restore_drill(
        repo_id=repo.id,
        snapshot_id=run.snapshot_id or "",
        job_id=job.id,
        comparison_mode="restic_verify_only",
        actor="test",
    )
    assert drill.status == "PASSED"
    assert drill.temp_dir_cleaned
    assert services.jobs.get(job.id).verification_state == "RESTORE_DRILL_PASSED"

    target = tmp_path / "restored"
    preview = services.restores.preview(
        repository_id=repo.id,
        snapshot_id=run.snapshot_id or "",
        target_path=str(target),
        overwrite="never",
        actor="test",
    )
    assert preview["conflict_count"] == 0
    operation = services.restores.execute(
        operation_id=preview["operation_id"],
        preview_token=preview["preview_token"],
        actor="test",
    )
    assert operation.status == "SUCCEEDED", operation.error_message
    restored = list(target.rglob("hello.txt"))
    assert restored, "hello.txt was not restored"
    assert restored[0].read_text(encoding="utf-8") == "hello ironclad\n"

    retention = services.retention.preview(
        repo_id=repo.id,
        job_id=job.id,
        policy={"keep_last": 1},
        prune=False,
        actor="test",
    )
    assert retention["kept_count"] == 1
    assert retention["removed_count"] == 0
    assert retention["preview_token"]

    health = services.health.evaluate(persist=False, notify=False)
    assert health["status"] in {"HEALTHY", "WARNING", "CRITICAL"}
    overview = services.overview.build()
    assert overview["readiness"]["jobs_verified_recoverable"] >= 1


def test_verification_failure_is_reported(
    services_with_restic: Services,
    tmp_path: Path,
    password_file: Path,
    source_dir: Path,
) -> None:
    services = services_with_restic
    repo = make_repository(services, tmp_path, password_file, name="bad-repo")
    job = make_job(services, repo.id, source_dir, name="bad-job")
    run = services.backups.run_now(job.id, trigger="cli", actor="test")
    assert run.status == "SUCCEEDED"
    storage = tmp_path / "repository" / "data"
    victim = next((path for path in storage.rglob("*") if path.is_file()), None)
    assert victim is not None
    victim.chmod(0o644)
    victim.write_bytes(b"corrupted")
    result = services.verification.run_check(repo_id=repo.id, mode="read_data_subset", subset="1/1", actor="test")
    assert result.status == "FAILED"
    assert (result.errors_found_count or 0) > 0
