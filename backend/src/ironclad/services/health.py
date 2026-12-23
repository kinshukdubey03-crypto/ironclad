"""Deterministic health rule engine (H-001 .. H-014)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import (
    BackupJob,
    HealthFinding,
    JobRun,
    Repository,
    RestoreTest,
    ScheduleState,
    Verification,
    utcnow,
)
from ironclad.engines.base import EngineError
from ironclad.locking.locks import LockManager, age_seconds, lock_is_held
from ironclad.security.secrets import CredentialError, validate_password_file
from ironclad.services.repositories import RepositoryService
from ironclad.services.storage import statvfs_facts

SEVERITY_ORDER = {"INFO": 0, "WARNING": 1, "CRITICAL": 2}


@dataclass
class Finding:
    rule_id: str
    fingerprint: str
    severity: str
    title: str
    explanation: str
    recommended_action: str
    affected_type: str = "system"
    affected_id: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)


DEFAULT_THRESHOLDS = {
    "verification_overdue_seconds": 7 * 24 * 3600,
    "drill_overdue_seconds": 30 * 24 * 3600,
}


class HealthEngine:
    def __init__(
        self,
        factory: sessionmaker[Session],
        settings: Settings,
        repositories: RepositoryService,
        locks: LockManager,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.repositories = repositories
        self.locks = locks

    def evaluate(self, *, persist: bool = True, notify: bool = True) -> dict[str, Any]:
        findings = self._compute()
        if persist:
            self._persist(findings)
            if notify:
                from ironclad.services.notifications import NotificationService

                NotificationService(self.factory, self.settings).deliver_pending_findings()
        critical = sum(1 for f in findings if f.severity == "CRITICAL")
        warning = sum(1 for f in findings if f.severity == "WARNING")
        if critical:
            status = "CRITICAL"
        elif warning:
            status = "WARNING"
        else:
            status = self._overall_known(findings)
        return {
            "status": status,
            "critical_count": critical,
            "warning_count": warning,
            "findings": [
                {
                    "rule_id": f.rule_id,
                    "fingerprint": f.fingerprint,
                    "severity": f.severity,
                    "title": f.title,
                    "explanation": f.explanation,
                    "recommended_action": f.recommended_action,
                    "affected_type": f.affected_type,
                    "affected_id": f.affected_id,
                    "evidence": f.evidence,
                }
                for f in sorted(findings, key=lambda f: (-SEVERITY_ORDER[f.severity], f.rule_id))
            ],
        }

    def _overall_known(self, findings: list[Finding]) -> str:
        if findings:
            return "WARNING"
        return "HEALTHY"

    # -- computation ----------------------------------------------------
    def _compute(self) -> list[Finding]:
        findings: list[Finding] = []
        session = self.factory()
        try:
            jobs = list(session.scalars(select(BackupJob)).all())
            repos = {repo.id: repo for repo in session.scalars(select(Repository)).all()}
            if not repos:
                findings.append(
                    Finding(
                        "H-014",
                        "H-014:no-repos",
                        "WARNING",
                        "No backup repositories configured",
                        "IRONCLAD has no repository to protect, so recovery is not configured yet.",
                        "Add a local repository on the Repositories page.",
                        "system",
                        None,
                        {},
                    )
                )
            if not jobs:
                findings.append(
                    Finding(
                        "H-014",
                        "H-014:no-jobs",
                        "WARNING",
                        "No backup jobs configured",
                        "No source path is being backed up, so there is no recovery point.",
                        "Create a backup job and run it.",
                        "system",
                        None,
                        {},
                    )
                )
            for job in jobs:
                findings.extend(self._job_findings(session, job, repos.get(job.repository_id)))
            for repo in repos.values():
                findings.extend(self._repo_findings(session, repo))
            findings.extend(self._lock_findings())
            findings.extend(self._capability_findings())
            return findings
        finally:
            session.close()

    def _job_findings(
        self, session: Session, job: BackupJob, repo: Repository | None
    ) -> list[Finding]:
        findings: list[Finding] = []
        runs = list(
            session.scalars(
                select(JobRun)
                .where(JobRun.job_id == job.id, JobRun.status.notin_(["QUEUED", "RUNNING"]))
                .order_by(JobRun.started_at.desc())
                .limit(10)
            ).all()
        )
        latest = runs[0] if runs else None
        if latest is not None:
            if latest.status == "FAILED" or latest.status == "TIMED_OUT":
                findings.append(
                    Finding(
                        "H-001",
                        f"H-001:{job.id}",
                        "CRITICAL",
                        f"Last backup for {job.name} did not succeed",
                        f"The most recent run ended as {latest.status}"
                        + (f" ({latest.error_message})" if latest.error_message else "."),
                        "Fix the cause of the failure, then run the job again and verify the snapshot.",
                        "job",
                        job.id,
                        {"run_id": latest.id, "status": latest.status, "error_code": latest.error_code},
                    )
                )
            consecutive = 0
            for run in runs:
                if run.status in {"FAILED", "TIMED_OUT"}:
                    consecutive += 1
                else:
                    break
            if consecutive >= 2:
                findings.append(
                    Finding(
                        "H-002",
                        f"H-002:{job.id}",
                        "CRITICAL",
                        f"{consecutive} consecutive failed backups for {job.name}",
                        "Repeated failures mean the recovery point is drifting and may already breach the RPO target.",
                        "Investigate the run logs, check storage and sources, then run and verify a backup.",
                        "job",
                        job.id,
                        {"consecutive_failures": consecutive},
                    )
                )
            if latest.status == "PARTIAL_SUCCESS":
                findings.append(
                    Finding(
                        "H-003",
                        f"H-003:{job.id}",
                        "WARNING",
                        f"Partial backup for {job.name}",
                        "restic exited 3: some files could not be read, so this snapshot is incomplete.",
                        "Fix unreadable paths or permission errors, then take a new full backup.",
                        "job",
                        job.id,
                        {"run_id": latest.id, "snapshot_id": latest.snapshot_id},
                    )
                )
        state = session.get(ScheduleState, job.id)
        if state is not None and job.schedule_enabled and jinja_missed(state):
            severity = "CRITICAL" if consecutive_missed(session, job, state) >= 2 else "WARNING"
            findings.append(
                Finding(
                    "H-004",
                    f"H-004:{job.id}",
                    severity,
                    f"Missed schedule window for {job.name}",
                    "systemd reports no trigger for the expected window. The last automatic run is late.",
                    "Check the timer (`systemctl --user list-timers`), sync the schedule, and run the job.",
                    "job",
                    job.id,
                    {
                        "expected_prev_run_at": (
                            state.expected_prev_run_at.isoformat() if state.expected_prev_run_at else None
                        )
                    },
                )
            )
        verifications = list(
            session.scalars(
                select(Verification)
                .where(Verification.job_id == job.id, Verification.status.in_(["PASSED", "FAILED"]))
                .order_by(Verification.ended_at.desc())
                .limit(1)
            ).all()
        )
        latest_verification = verifications[0] if verifications else None
        if latest_verification is not None and latest_verification.status == "FAILED":
            findings.append(
                Finding(
                    "H-005",
                    f"H-005:{job.id}",
                    "CRITICAL",
                    f"Verification failed for {job.name}",
                    "A repository check reported errors or broken packs. Data may be damaged.",
                    "Read the verification details, run `restic repair index` if suggested, and test a restore.",
                    "job",
                    job.id,
                    {"verification_id": latest_verification.id},
                )
            )
        interval = job.verification_interval_seconds or DEFAULT_THRESHOLDS["verification_overdue_seconds"]
        if job.last_full_success_at is not None:
            reference = (
                latest_verification.ended_at
                if latest_verification is not None and latest_verification.ended_at
                else None
            )
            due_from = reference or job.last_full_success_at
            if (utcnow() - due_from).total_seconds() > interval:
                findings.append(
                    Finding(
                        "H-006",
                        f"H-006:{job.id}",
                        "WARNING",
                        f"Verification overdue for {job.name}",
                        f"No passing verification within the last {int(interval // 86400)} days.",
                        "Run a metadata or read-data-subset check.",
                        "job",
                        job.id,
                        {
                            "interval_seconds": interval,
                            "last_verified_at": reference.isoformat() if reference else None,
                        },
                    )
                )
        drills = list(
            session.scalars(
                select(RestoreTest)
                .where(RestoreTest.job_id == job.id, RestoreTest.status.in_(["PASSED", "FAILED"]))
                .order_by(RestoreTest.ended_at.desc())
                .limit(1)
            ).all()
        )
        latest_drill = drills[0] if drills else None
        drill_interval = job.restore_drill_interval_seconds or DEFAULT_THRESHOLDS["drill_overdue_seconds"]
        if latest_drill is not None and latest_drill.status == "FAILED":
            findings.append(
                Finding(
                    "H-007",
                    f"H-007:{job.id}",
                    "CRITICAL",
                    f"Restore drill failed for {job.name}",
                    "A restore into an isolated directory failed or produced mismatched data. "
                    "The backup may not be recoverable.",
                    "Inspect the drill report; check repository integrity and restore permissions.",
                    "job",
                    job.id,
                    {"restore_test_id": latest_drill.id},
                )
            )
        elif job.last_full_success_at is not None:
            reference = latest_drill.ended_at if latest_drill is not None else None
            due_from = reference or job.last_full_success_at
            if (utcnow() - due_from).total_seconds() > drill_interval:
                findings.append(
                    Finding(
                        "H-007",
                        f"H-007:overdue:{job.id}",
                        "WARNING",
                        f"Restore drill overdue for {job.name}",
                        f"No passing restore drill within the last {int(drill_interval // 86400)} days.",
                        "Run a restore drill to prove the snapshot can actually be recovered.",
                        "job",
                        job.id,
                        {"interval_seconds": drill_interval},
                    )
                )
        if latest is None and job.enabled:
            findings.append(
                Finding(
                    "H-014",
                    f"H-014:{job.id}",
                    "WARNING",
                    f"Job {job.name} has never run",
                    "No backup run exists for this job, so there is no recovery point.",
                    "Run the job and verify the resulting snapshot.",
                    "job",
                    job.id,
                    {"repository_id": job.repository_id},
                )
            )
        for path in job.source_paths:
            if not Path(path).exists():
                findings.append(
                    Finding(
                        "H-011",
                        f"H-011:{job.id}:{path}",
                        "CRITICAL",
                        f"Source path missing for {job.name}",
                        f"The configured source path does not exist: {path}",
                        "Restore the path, fix the mount, or update the job configuration.",
                        "job",
                        job.id,
                        {"path": path},
                    )
                )
        if repo is not None and repo.availability_state == "AUTH_FAILED":
            findings.append(
                Finding(
                    "H-012",
                    f"H-012:{job.id}",
                    "CRITICAL",
                    f"Repository credentials rejected for {repo.name}",
                    "restic reported that the repository password is not accepted.",
                    "Check the credential reference; IRONCLAD never stores or exposes the password.",
                    "repository",
                    repo.id,
                    {"state": repo.availability_state},
                )
            )
        return findings

    def _repo_findings(self, session: Session, repo: Repository) -> list[Finding]:
        findings: list[Finding] = []
        if repo.availability_state != "AVAILABLE":
            if repo.availability_state == "UNKNOWN":
                return [
                    Finding(
                        "H-014",
                        f"H-014:repo:{repo.id}",
                        "WARNING",
                        f"Repository {repo.name} has never been probed",
                        "IRONCLAD cannot confirm availability yet.",
                        "Run a repository probe.",
                        "repository",
                        repo.id,
                        {"state": repo.availability_state},
                    )
                ]
            findings.append(
                Finding(
                    "H-008",
                    f"H-008:{repo.id}",
                    "CRITICAL",
                    f"Repository {repo.name} is {repo.availability_state}",
                    repo.last_error_message or "The repository is not currently available.",
                    "Check the mount, the path, the sentinel file and credentials, then probe again.",
                    "repository",
                    repo.id,
                    {"state": repo.availability_state, "code": repo.last_error_code},
                )
            )
        facts = statvfs_facts(Path(repo.location) if Path(repo.location).exists() else Path(repo.location).parent)
        if facts.get("available"):
            free_pct = facts.get("free_pct")
            inode_pct = facts.get("inodes_free_pct")
            if isinstance(free_pct, (int, float)):
                if free_pct < self.settings.low_disk_crit_pct:
                    findings.append(
                        Finding(
                            "H-010",
                            f"H-010:{repo.id}",
                            "CRITICAL",
                            f"Critically low disk space at {repo.name}",
                            f"Only {free_pct}% of the filesystem is free.",
                            "Free space or move the repository to a larger filesystem.",
                            "repository",
                            repo.id,
                            {"free_pct": free_pct},
                        )
                    )
                elif free_pct < self.settings.low_disk_warn_pct:
                    findings.append(
                        Finding(
                            "H-010",
                            f"H-010:{repo.id}",
                            "WARNING",
                            f"Low disk space at {repo.name}",
                            f"Only {free_pct}% of the filesystem is free.",
                            "Free space before the next backup and prune.",
                            "repository",
                            repo.id,
                            {"free_pct": free_pct},
                        )
                    )
            if isinstance(inode_pct, (int, float)) and facts.get("inodes_total"):
                if inode_pct < self.settings.low_inode_crit_pct:
                    findings.append(
                        Finding(
                            "H-010",
                            f"H-010:inodes:{repo.id}",
                            "CRITICAL",
                            f"Critically low inodes at {repo.name}",
                            f"Only {inode_pct}% of inodes are free.",
                            "Remove unneeded files or move the repository.",
                            "repository",
                            repo.id,
                            {"inodes_free_pct": inode_pct},
                        )
                    )
                elif inode_pct < self.settings.low_inode_warn_pct:
                    findings.append(
                        Finding(
                            "H-010",
                            f"H-010:inodes:{repo.id}",
                            "WARNING",
                            f"Low inodes at {repo.name}",
                            f"Only {inode_pct}% of inodes are free.",
                            "Plan more inode capacity for the repository filesystem.",
                            "repository",
                            repo.id,
                            {"inodes_free_pct": inode_pct},
                        )
                    )
        if repo.credential_type == "password_file":
            try:
                validate_password_file(Path(repo.credential_ref))
            except CredentialError as exc:
                findings.append(
                    Finding(
                        "H-012",
                        f"H-012:cred:{repo.id}",
                        "CRITICAL",
                        f"Insecure or unreadable credential file for {repo.name}",
                        str(exc),
                        "Run chmod 600 on the password file, or recreate it with correct ownership.",
                        "repository",
                        repo.id,
                        {"credential_type": repo.credential_type},
                    )
                )
        return findings

    def _lock_findings(self) -> list[Finding]:
        findings: list[Finding] = []
        if not self.locks.lock_dir.exists():
            return findings
        for path in self.locks.lock_dir.glob("*.lock"):
            if not lock_is_held(path):
                continue
            age = age_seconds(path) or 0
            if age > self.settings.stale_lock_warn_seconds:
                severity = "CRITICAL" if age > self.settings.stale_lock_crit_seconds else "WARNING"
                findings.append(
                    Finding(
                        "H-009",
                        f"H-009:{path.name}",
                        severity,
                        "A long-held IRONCLAD lock exists",
                        f"{path.name} has been held for {int(age // 3600)} hours.",
                        "Confirm no backup is active, then remove the stale lock record.",
                        "system",
                        None,
                        {"lock": path.name, "age_seconds": age},
                    )
                )
        return findings

    def _capability_findings(self) -> list[Finding]:
        findings: list[Finding] = []
        try:
            caps = self.repositories.capabilities()
        except EngineError as exc:
            return [
                Finding(
                    "H-013",
                    "H-013:missing",
                    "CRITICAL",
                    "restic is not usable",
                    str(exc),
                    "Install restic 0.20.0 or newer and set IRONCLAD_RESTIC_BIN.",
                    "system",
                    None,
                    {},
                )
            ]
        if caps.advisories:
            findings.append(
                Finding(
                    "H-013",
                    "H-013:version",
                    "WARNING",
                    f"restic {caps.version.raw} has known limitations",
                    " ".join(caps.advisories),
                    "Upgrade restic to 0.20.0 or newer.",
                    "system",
                    None,
                    {"version": caps.version.raw},
                )
            )
        return findings

    # -- persistence ----------------------------------------------------
    def _persist(self, findings: list[Finding]) -> None:
        session = self.factory()
        try:
            active = list(
                session.scalars(
                    select(HealthFinding).where(HealthFinding.status.in_(["ACTIVE", "ACKNOWLEDGED"]))
                ).all()
            )
            by_fingerprint = {row.fingerprint: row for row in active}
            seen: set[str] = set()
            for finding in findings:
                seen.add(finding.fingerprint)
                existing = by_fingerprint.get(finding.fingerprint)
                if existing is not None:
                    existing.last_seen_at = utcnow()
                    existing.severity = finding.severity
                    existing.title = finding.title
                    existing.explanation = finding.explanation
                    existing.evidence = finding.evidence
                    existing.recommended_action = finding.recommended_action
                    if existing.status == "RESOLVED":
                        existing.status = "ACTIVE"
                        existing.resolved_at = None
                else:
                    session.add(
                        HealthFinding(
                            rule_id=finding.rule_id,
                            fingerprint=finding.fingerprint,
                            severity=finding.severity,
                            status="ACTIVE",
                            title=finding.title,
                            explanation=finding.explanation,
                            evidence=finding.evidence,
                            affected_type=finding.affected_type,
                            affected_id=finding.affected_id,
                            recommended_action=finding.recommended_action,
                        )
                    )
            for row in active:
                if row.fingerprint not in seen:
                    row.status = "RESOLVED"
                    row.resolved_at = utcnow()
            session.commit()
        finally:
            session.close()


def jinja_missed(state: ScheduleState) -> bool:
    return bool(state.missed_run)


def consecutive_missed(session: Session, job: BackupJob, state: ScheduleState) -> int:
    if state.expected_prev_run_at is None:
        return 0
    last = state.last_triggered_at or job.last_full_success_at
    if last is None:
        return 2
    delta = state.expected_prev_run_at - last
    if delta <= timedelta(0):
        return 0
    interval = delta.total_seconds()
    return max(1, min(5, int(interval / 3600) + 1)) if interval else 1
