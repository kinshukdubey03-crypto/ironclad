"""JSON, Markdown and HTML reports with strict output escaping."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ironclad.config import Settings
from ironclad.db.models import AuditEvent, HealthFinding, JobRun, utcnow
from ironclad.security.secrets import redactor, write_private_file
from ironclad.services.restores import RestoreService
from ironclad.services.storage import human_bytes


class ReportError(ValueError):
    pass


def _md_escape(value: object) -> str:
    text = str(value)
    for char in ("\\", "`", "*", "_", "[", "]", "<", ">", "|"):
        text = text.replace(char, "\\" + char)
    return text.replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    lines = [f"# {_md_escape(report.get('title', 'IRONCLAD report'))}", ""]
    lines.append(f"Generated: {report.get('generated_at', '')}")
    lines.append("")
    for section in report.get("sections", []):
        lines.append(f"## {_md_escape(section['heading'])}")
        lines.append("")
        rows = section.get("rows") or []
        if rows and isinstance(rows[0], dict):
            keys = list(rows[0].keys())
            lines.append("| " + " | ".join(_md_escape(k) for k in keys) + " |")
            lines.append("|" + "|".join("---" for _ in keys) + "|")
            for row in rows:
                lines.append("| " + " | ".join(_md_escape(row.get(k, "")) for k in keys) + " |")
        elif rows:
            lines.extend(f"- {_md_escape(row)}" for row in rows)
        else:
            lines.append("_No data._")
        lines.append("")
    return "\n".join(lines) + "\n"


def render_html(report: dict[str, Any]) -> str:
    esc = html.escape
    parts = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        f"<title>{esc(str(report.get('title', 'IRONCLAD report')))}</title>",
        "<style>body{font-family:ui-sans-serif,system-ui,sans-serif;background:#0b0f14;"
        "color:#dbe4ef;margin:2rem}h1,h2{color:#eaf1fb}table{border-collapse:collapse;"
        "width:100%;margin-bottom:2rem}th,td{border:1px solid #25303d;padding:.5rem;"
        "text-align:left;font-variant-numeric:tabular-nums}th{background:#171e27}"
        ".CRITICAL{color:#ff8b8b}.WARNING{color:#ffd479}.SUCCEEDED{color:#7ee2a8}</style>",
        "</head><body>",
        f"<h1>{esc(str(report.get('title', 'IRONCLAD report')))}</h1>",
        f"<p>Generated: {esc(str(report.get('generated_at', '')))}</p>",
    ]
    for section in report.get("sections", []):
        parts.append(f"<h2>{esc(str(section['heading']))}</h2>")
        rows = section.get("rows") or []
        if rows and isinstance(rows[0], dict):
            keys = list(rows[0].keys())
            parts.append("<table><thead><tr>")
            parts.extend(f"<th>{esc(str(k))}</th>" for k in keys)
            parts.append("</tr></thead><tbody>")
            for row in rows:
                parts.append("<tr>")
                for key in keys:
                    value = row.get(key, "")
                    cls = esc(str(value)) if str(value) in {"CRITICAL", "WARNING", "SUCCEEDED"} else ""
                    parts.append(
                        f'<td class="{cls}">{esc(str(value))}</td>'
                    )
                parts.append("</tr>")
            parts.append("</tbody></table>")
        elif rows:
            parts.append("<ul>")
            parts.extend(f"<li>{esc(str(row))}</li>" for row in rows)
            parts.append("</ul>")
        else:
            parts.append("<p><em>No data.</em></p>")
    parts.append("</body></html>")
    return "".join(parts)


class ReportService:
    def __init__(
        self,
        factory: sessionmaker[Session],
        settings: Settings,
        restores: RestoreService,
    ) -> None:
        self.factory = factory
        self.settings = settings
        self.restores = restores

    def build(self, kind: str, ref: str | None = None) -> dict[str, Any]:
        if kind == "recovery":
            if not ref:
                raise ReportError("recovery reports need a restore operation id")
            operation = self.restores.get(ref)
            data = self.restores.report(operation.id)
            return {
                "kind": "recovery",
                "title": f"IRONCLAD recovery report {operation.id}",
                "generated_at": utcnow().isoformat() + "Z",
                "sections": [
                    {
                        "heading": "Restore summary",
                        "rows": [
                            {
                                "field": "Status",
                                "value": data["status"],
                                "detail": data["error_message"] or "",
                            },
                            {
                                "field": "Snapshot",
                                "value": data["snapshot_id"],
                                "detail": data["target_path"],
                            },
                            {
                                "field": "Files restored",
                                "value": data["files_restored"],
                                "detail": f"skipped {data['files_skipped']}",
                            },
                            {
                                "field": "Bytes restored",
                                "value": human_bytes(data["bytes_restored"]),
                                "detail": "",
                            },
                            {
                                "field": "Verification",
                                "value": "PASSED" if data["verification_passed"] else "NOT PASSED",
                                "detail": "restic --verify during restore",
                            },
                        ],
                    },
                    {
                        "heading": "SHA-256 evidence",
                        "rows": data["sha256_evidence"],
                    },
                ],
            }
        if kind == "status":
            session = self.factory()
            try:
                runs = list(
                    session.scalars(select(JobRun).order_by(JobRun.started_at.desc()).limit(50)).all()
                )
                findings = list(
                    session.scalars(
                        select(HealthFinding)
                        .where(HealthFinding.status.in_(["ACTIVE", "ACKNOWLEDGED"]))
                        .limit(100)
                    ).all()
                )
            finally:
                session.close()
            return {
                "kind": "status",
                "title": "IRONCLAD status report",
                "generated_at": utcnow().isoformat() + "Z",
                "sections": [
                    {
                        "heading": "Active findings",
                        "rows": [
                            {
                                "rule": f.rule_id,
                                "severity": f.severity,
                                "title": f.title,
                                "status": f.status,
                                "detected": f.detected_at.isoformat(),
                            }
                            for f in findings
                        ],
                    },
                    {
                        "heading": "Recent runs",
                        "rows": [
                            {
                                "job": r.job_id,
                                "status": r.status,
                                "started": r.started_at.isoformat() if r.started_at else "",
                                "snapshot": r.snapshot_short_id or "",
                                "files": r.total_files_processed,
                            }
                            for r in runs
                        ],
                    },
                ],
            }
        if kind == "audit":
            session = self.factory()
            try:
                events = list(
                    session.scalars(
                        select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(500)
                    ).all()
                )
            finally:
                session.close()
            return {
                "kind": "audit",
                "title": "IRONCLAD audit report",
                "generated_at": utcnow().isoformat() + "Z",
                "sections": [
                    {
                        "heading": "Audit events (redacted)",
                        "rows": [
                            {
                                "time": e.created_at.isoformat(),
                                "actor": e.actor,
                                "action": e.action,
                                "outcome": e.outcome,
                                "resource": f"{e.resource_type}:{e.resource_id or ''}",
                                "metadata": json.dumps(redactor.redact_obj(e.metadata_redacted)),
                            }
                            for e in events
                        ],
                    }
                ],
            }
        raise ReportError(f"unknown report kind: {kind}")

    def generate(
        self, kind: str, fmt: str = "json", ref: str | None = None, *, write: bool = True
    ) -> tuple[dict[str, Any], str, Path | None]:
        if fmt not in {"json", "md", "html"}:
            raise ReportError("format must be json, md or html")
        report = self.build(kind, ref)
        if fmt == "json":
            content = json.dumps(report, indent=2, ensure_ascii=False, default=str)
        elif fmt == "md":
            content = render_markdown(report)
        else:
            content = render_html(report)
        path: Path | None = None
        if write:
            self.settings.report_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            path = self.settings.report_dir / f"{kind}-{utcnow().strftime('%Y%m%d-%H%M%S')}.{fmt}"
            write_private_file(path, content)
        return report, content, path
