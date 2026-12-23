"""In-app, JSONL and optional hardened SMTP notifications."""

from __future__ import annotations

import json
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import HealthFinding, Notification, utcnow

logger = logging.getLogger("ironclad.notifications")

HEADER_FORBIDDEN = ("\r", "\n", "\x00")


class NotificationError(RuntimeError):
    pass


def _clean_header(value: str, *, field: str) -> str:
    if any(char in value for char in HEADER_FORBIDDEN):
        raise NotificationError(f"{field} contains a newline or NUL byte")
    return value.strip()


def build_message(*, subject: str, body: str, sender: str, recipient: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = _clean_header(subject, field="subject")[:200]
    message["From"] = _clean_header(sender, field="from")
    message["To"] = _clean_header(recipient, field="to")
    message.set_content(body[:100_000])
    return message


class NotificationService:
    def __init__(self, factory: sessionmaker[Session], settings: Settings) -> None:
        self.factory = factory
        self.settings = settings

    def _jsonl_sink(self, payload: dict[str, Any]) -> None:
        path = self.settings.log_dir / "notifications.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")

    def deliver_pending_findings(self) -> int:
        session = self.factory()
        created = 0
        try:
            findings = list(
                session.scalars(
                    select(HealthFinding).where(HealthFinding.status == "ACTIVE")
                ).all()
            )
            notified = {
                row[0]
                for row in session.execute(
                    select(Notification.finding_id).where(Notification.finding_id.is_not(None))
                ).all()
            }
            for finding in findings:
                if finding.id in notified or finding.severity == "INFO":
                    continue
                notification = Notification(
                    finding_id=finding.id,
                    channel="in_app",
                    severity=finding.severity,
                    title=finding.title,
                    message=finding.explanation,
                    delivery_status="DELIVERED",
                )
                session.add(notification)
                self._jsonl_sink(
                    {
                        "ts": utcnow().isoformat() + "Z",
                        "finding_id": finding.id,
                        "rule_id": finding.rule_id,
                        "severity": finding.severity,
                        "title": finding.title,
                    }
                )
                created += 1
                channel_status = self._maybe_smtp(finding)
                if channel_status != "DISABLED":
                    session.add(
                        Notification(
                            finding_id=finding.id,
                            channel="smtp",
                            severity=finding.severity,
                            title=finding.title,
                            message=finding.explanation,
                            delivery_status=channel_status,
                        )
                    )
            session.commit()
            return created
        finally:
            session.close()

    def _maybe_smtp(self, finding: HealthFinding) -> str:
        if not self.settings.smtp_enabled:
            return "DISABLED"
        if not self.settings.smtp_to:
            return "FAILED"
        password = os.environ.get(self.settings.smtp_password_env, "")
        body = (
            f"IRONCLAD health alert\n\nSeverity: {finding.severity}\n"
            f"Rule: {finding.rule_id}\nTitle: {finding.title}\n\n"
            f"{finding.explanation}\n\nRecommended action: {finding.recommended_action}\n"
        )
        try:
            message = build_message(
                subject=f"[IRONCLAD {finding.severity}] {finding.title}",
                body=body,
                sender=self.settings.smtp_from,
                recipient=self.settings.smtp_to,
            )
            context = ssl.create_default_context()
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=15) as smtp:
                if self.settings.smtp_starttls:
                    smtp.starttls(context=context)
                if self.settings.smtp_username:
                    smtp.login(self.settings.smtp_username, password)
                smtp.send_message(message)
            return "DELIVERED"
        except (smtplib.SMTPException, OSError, NotificationError) as exc:
            logger.warning("smtp delivery failed: %s", type(exc).__name__)
            return "FAILED"

    def list_all(self, *, unread_only: bool = False, limit: int = 50) -> list[Notification]:
        session = self.factory()
        try:
            stmt = select(Notification).where(Notification.channel == "in_app")
            if unread_only:
                stmt = stmt.where(Notification.read_at.is_(None))
            return list(session.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit)).all())
        finally:
            session.close()

    def mark_read(self, notification_id: str) -> Notification:
        session = self.factory()
        try:
            row = session.get(Notification, notification_id)
            if row is None:
                raise LookupError(f"notification {notification_id} not found")
            row.read_at = utcnow()
            session.commit()
            return row
        finally:
            session.close()
