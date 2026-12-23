"""Per-run JSONL logs that back the CLI tail and the SSE stream."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from ironclad.db.models import utcnow
from ironclad.security.secrets import redactor


class RunLog:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def path(self, run_id: str) -> Path:
        safe = "".join(ch for ch in run_id if ch.isalnum() or ch in "-_")[:64]
        return self.directory / f"run-{safe}.jsonl"

    def append(self, run_id: str, event: str, **fields: Any) -> None:
        path = self.path(run_id)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        payload = {
            "ts": utcnow().isoformat() + "Z",
            "event": event,
            **redactor.redact_obj(fields),
        }
        line = json.dumps(payload, ensure_ascii=False, default=str)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    def read(self, run_id: str, *, offset: int = 0, limit: int = 500) -> list[dict[str, Any]]:
        path = self.path(run_id)
        if not path.exists():
            return []
        events: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for index, line in enumerate(handle):
                if index < offset:
                    continue
                if len(events) >= limit:
                    break
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
        return events

    def tail(self, run_id: str, *, max_lines: int = 200) -> str:
        path = self.path(run_id)
        if not path.exists():
            return ""
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])

    def follow(self, run_id: str, *, max_seconds: float = 3600, poll: float = 0.5) -> Iterator[str]:
        """Yield new JSONL lines until the run log is quiet for a moment."""
        path = self.path(run_id)
        position = 0
        started = time.monotonic()
        idle = 0.0
        while time.monotonic() - started < max_seconds:
            if path.exists():
                with path.open("r", encoding="utf-8", errors="replace") as handle:
                    handle.seek(position)
                    chunk = handle.read()
                    position = handle.tell()
                if chunk:
                    idle = 0.0
                    for line in chunk.splitlines():
                        if line.strip():
                            yield line
                else:
                    idle += poll
            else:
                idle += poll
            if idle >= 5.0:
                return
            time.sleep(poll)
