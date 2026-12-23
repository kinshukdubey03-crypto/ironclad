"""Streaming and batch parsers for restic JSON output."""

from __future__ import annotations

import json
from typing import Any

from ironclad.engines.base import LsEntry, Snapshot, StatsResult


def iter_json_objects(lines: list[str]) -> list[dict[str, Any]]:
    objects: list[dict[str, Any]] = []
    for line in lines:
        line = line.strip()
        if not line or not line.startswith(("{", "[")):
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            objects.append(data)
        elif isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
    return objects


def parse_backup_summary(lines: list[str]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for obj in iter_json_objects(lines):
        if obj.get("message_type") == "summary" or (
            "snapshot_id" in obj and "total_files_processed" in obj
        ):
            summary = obj
    return summary


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_snapshot_object(obj: dict[str, Any]) -> Snapshot:
    return Snapshot(
        id=str(obj.get("id", "")),
        short_id=str(obj.get("short_id", "")) or str(obj.get("id", ""))[:8],
        time=str(obj.get("time", "")),
        hostname=str(obj.get("hostname", "")),
        paths=[str(p) for p in obj.get("paths") or []],
        tags=[str(t) for t in obj.get("tags") or []],
        parent=obj.get("parent"),
        program_version=str(obj.get("program_version", "")),
        summary=obj.get("summary") or {},
    )


def parse_snapshots_text(text: str) -> list[Snapshot]:
    text = text.strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Fall back to JSONL objects.
        data = iter_json_objects(text.splitlines())
    items = data if isinstance(data, list) else [data]
    return [parse_snapshot_object(obj) for obj in items if isinstance(obj, dict) and obj.get("id")]


def parse_ls_lines(lines: list[str], *, limit: int = 5000) -> tuple[list[LsEntry], bool]:
    entries: list[LsEntry] = []
    truncated = False
    for obj in iter_json_objects(lines):
        if obj.get("struct_type") != "node":
            continue
        if len(entries) >= limit:
            truncated = True
            break
        entries.append(
            LsEntry(
                path=str(obj.get("path", "")),
                name=str(obj.get("name", "")),
                type=str(obj.get("type", "file")),
                size=_as_int(obj.get("size")),
                mode=str(obj.get("mode", "")),
                mtime=str(obj.get("mtime", "")),
                struct_type="node",
            )
        )
    return entries, truncated


def parse_stats_text(text: str) -> StatsResult:
    text = text.strip()
    if not text:
        return StatsResult()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        objects = iter_json_objects(text.splitlines())
        data = objects[-1] if objects else {}
    if not isinstance(data, dict):
        return StatsResult()
    total = data.get("total_size")
    return StatsResult(
        total_size=_as_int(total) if total is not None else None,
        total_file_count=_as_int(data.get("total_file_count"))
        if data.get("total_file_count") is not None
        else None,
        compression_ratio=data.get("compression_ratio"),
        compression_progress=data.get("compression_progress"),
        compression_space_saving=data.get("compression_space_saving"),
        raw=data,
    )


def parse_check_output(stdout: list[str], stderr: list[str]) -> tuple[list[str], list[str], bool, dict[str, Any]]:
    """Return (errors, broken_packs, suggest_repair_index, details)."""
    errors: list[str] = []
    broken: list[str] = []
    suggest_repair = False
    details: dict[str, Any] = {}
    for obj in iter_json_objects(stdout + stderr):
        message_type = obj.get("message_type")
        if message_type == "error" or obj.get("error"):
            message = obj.get("message") or obj.get("error")
            if message:
                errors.append(str(message))
            pack = obj.get("pack_id") or obj.get("pack")
            if pack:
                broken.append(str(pack))
        if message_type == "summary" or "suggest_repair_index" in obj:
            details = obj
            if obj.get("suggest_repair_index"):
                suggest_repair = True
            for error in obj.get("errors") or []:
                if isinstance(error, str):
                    errors.append(error)
        if obj.get("severity") == "error" and obj.get("message"):
            message = str(obj["message"])
            if message not in errors:
                errors.append(message)
    return errors, sorted(set(broken)), suggest_repair, details


def parse_forget_text(text: str) -> tuple[list[str], list[str], dict[str, Any]]:
    """Return (kept ids, removed ids, raw details) across restic versions."""
    text = text.strip()
    if not text:
        return [], [], {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return [], [], {"raw": text[:2000]}
    groups = data if isinstance(data, list) else [data]
    kept: list[str] = []
    removed: list[str] = []
    for group in groups:
        if not isinstance(group, dict):
            continue
        for snap in group.get("keep") or []:
            if isinstance(snap, dict) and snap.get("id"):
                kept.append(str(snap["id"]))
        for snap in group.get("remove") or []:
            if isinstance(snap, dict) and snap.get("id"):
                removed.append(str(snap["id"]))
    details = {"groups": len(groups)}
    return kept, removed, details


def parse_prune_output(stdout: list[str], stderr: list[str]) -> dict[str, Any]:
    for obj in reversed(iter_json_objects(stdout + stderr)):
        if obj.get("message_type") == "summary" or "bytes_freed" in obj or "data_removed" in obj:
            return dict(obj)
    return {}


def parse_restore_output(text: str) -> dict[str, Any]:
    text = text.strip()
    if not text:
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        objects = iter_json_objects(text.splitlines())
        data = objects[-1] if objects else {}
    return data if isinstance(data, dict) else {}


def parse_locks(list_output: str, details: list[str]) -> list[dict[str, Any]]:
    locks: list[dict[str, Any]] = []
    ids = [line.strip() for line in list_output.splitlines() if line.strip()]
    for index, lock_id in enumerate(ids):
        lock: dict[str, Any] = {"id": lock_id, "time": "", "hostname": "", "pid": None}
        if index < len(details):
            try:
                data = json.loads(details[index])
            except json.JSONDecodeError:
                data = {}
            lock.update(
                {
                    "time": str(data.get("time", "")),
                    "hostname": str(data.get("hostname", "")),
                    "username": str(data.get("username", "")),
                    "pid": data.get("pid"),
                }
            )
        locks.append(lock)
    return locks
