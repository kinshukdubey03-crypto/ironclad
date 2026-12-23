"""Wire the service layer once for CLI/API consumers."""

from __future__ import annotations

from dataclasses import dataclass

from ironclad.services.audit import AuditService
from ironclad.services.backups import BackupService
from ironclad.services.context import AppContext, build_context
from ironclad.services.doctor import DoctorService
from ironclad.services.health import HealthEngine
from ironclad.services.intelligence import IntelligenceService
from ironclad.services.jobs import JobService
from ironclad.services.notifications import NotificationService
from ironclad.services.overview import OverviewService
from ironclad.services.reports import ReportService
from ironclad.services.repositories import RepositoryService
from ironclad.services.restores import RestoreService
from ironclad.services.retention import RetentionService
from ironclad.services.runlog import RunLog
from ironclad.services.schedules import ScheduleService
from ironclad.services.snapshots import SnapshotService
from ironclad.services.storage import StorageService
from ironclad.services.verification import VerificationService


@dataclass
class Services:
    context: AppContext
    repositories: RepositoryService
    jobs: JobService
    backups: BackupService
    snapshots: SnapshotService
    verification: VerificationService
    restores: RestoreService
    retention: RetentionService
    schedules: ScheduleService
    storage: StorageService
    intelligence: IntelligenceService
    health: HealthEngine
    notifications: NotificationService
    reports: ReportService
    audit: AuditService
    doctor: DoctorService
    overview: OverviewService
    runlog: RunLog


def build_services(context: AppContext | None = None) -> Services:
    context = context or build_context()
    repositories = RepositoryService(context.session_factory, context.settings)
    jobs = JobService(context.session_factory)
    backups = BackupService(
        context.session_factory, context.settings, context.locks, repositories
    )
    snapshots = SnapshotService(context.session_factory, repositories)
    verification = VerificationService(
        context.session_factory, context.settings, context.locks, repositories
    )
    restores = RestoreService(
        context.session_factory, context.settings, context.locks, repositories
    )
    retention = RetentionService(
        context.session_factory, context.settings, context.locks, repositories
    )
    schedules = ScheduleService(context.session_factory, context.settings)
    storage = StorageService(context.session_factory)
    intelligence = IntelligenceService(context.session_factory, repositories)
    health = HealthEngine(
        context.session_factory, context.settings, repositories, context.locks
    )
    notifications = NotificationService(context.session_factory, context.settings)
    reports = ReportService(context.session_factory, context.settings, restores)
    audit_service = AuditService(context.session_factory)
    doctor = DoctorService(context.settings, context.session_factory, repositories)
    overview = OverviewService(context.session_factory, intelligence, storage)
    return Services(
        context=context,
        repositories=repositories,
        jobs=jobs,
        backups=backups,
        snapshots=snapshots,
        verification=verification,
        restores=restores,
        retention=retention,
        schedules=schedules,
        storage=storage,
        intelligence=intelligence,
        health=health,
        notifications=notifications,
        reports=reports,
        audit=audit_service,
        doctor=doctor,
        overview=overview,
        runlog=RunLog(context.settings.log_dir),
    )
