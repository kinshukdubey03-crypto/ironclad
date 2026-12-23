"""restic JSON parser behaviour, including malformed input."""

from __future__ import annotations

import json

from ironclad.engines.restic.parsers import (
    iter_json_objects,
    parse_backup_summary,
    parse_forget_text,
    parse_ls_lines,
    parse_prune_output,
    parse_restore_output,
    parse_snapshots_text,
    parse_stats_text,
)


def test_iter_json_objects_handles_bad_lines_and_arrays() -> None:
    lines = [
        "not json",
        '{"message_type":"status"}',
        "",
        "{broken",
        '[{"a":1},{"b":2}]',
    ]
    objects = list(iter_json_objects(lines))
    assert objects == [{"message_type": "status"}, {"a": 1}, {"b": 2}]


def test_snapshot_list_parsing() -> None:
    payload = [
        {
            "time": "2026-12-23T10:00:00Z",
            "tree": "t",
            "paths": ["/data"],
            "hostname": "host",
            "username": "u",
            "id": "a" * 64,
            "short_id": "aaaaaaaa",
            "tags": ["ironclad-job:job-1"],
            "program_version": "restic 0.20.0",
            "summary": {"total_bytes_processed": 1024, "total_files_processed": 3},
        }
    ]
    snapshots = parse_snapshots_text(json.dumps(payload))
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot.id == "a" * 64
    assert snapshot.short_id == "aaaaaaaa"
    assert snapshot.tags == ["ironclad-job:job-1"]
    assert snapshot.summary["total_bytes_processed"] == 1024


def test_snapshot_parsing_tolerates_empty_and_bad_json() -> None:
    assert parse_snapshots_text("") == []
    assert parse_snapshots_text("not json") == []
    assert parse_snapshots_text('[{"no_id": true}]') == []


def test_backup_summary() -> None:
    summary = parse_backup_summary(
        [
            json.dumps(
                {
                    "message_type": "summary",
                    "files_new": 1,
                    "files_changed": 2,
                    "files_unmodified": 3,
                    "data_added": 10,
                    "total_files_processed": 6,
                    "total_bytes_processed": 99,
                    "snapshot_id": "b" * 64,
                    "total_duration": 1.5,
                }
            )
        ]
    )
    assert summary["files_new"] == 1
    assert summary["files_changed"] == 2
    assert summary["total_files_processed"] == 6
    assert summary["total_duration"] == 1.5


def test_backup_summary_empty_without_summary() -> None:
    assert parse_backup_summary(['{"message_type":"status"}']) == {}


def test_ls_parsing_and_limit() -> None:
    lines = [
        json.dumps({"message_type": "snapshot", "paths": ["/data"]}),
        json.dumps(
            {
                "struct_type": "node",
                "name": "a.txt",
                "path": "/data/a.txt",
                "type": "file",
                "size": 5,
                "mode": "0644",
                "mtime": "2026-12-23T10:00:00Z",
            }
        ),
        json.dumps(
            {
                "struct_type": "node",
                "name": "sub",
                "path": "/data/sub",
                "type": "dir",
                "size": 0,
                "mode": "0755",
                "mtime": "2026-12-23T10:00:00Z",
            }
        ),
    ]
    entries, truncated = parse_ls_lines(lines, limit=10)
    assert [entry.name for entry in entries] == ["a.txt", "sub"]
    assert entries[0].size == 5
    assert truncated is False
    entries, truncated = parse_ls_lines(lines, limit=1)
    assert len(entries) == 1
    assert truncated is True


def test_forget_parsing_groups() -> None:
    payload = [
        {"keep": [{"id": "1"}], "remove": [{"id": "2"}, {"id": "3"}]},
    ]
    kept, removed, details = parse_forget_text(json.dumps(payload))
    assert kept == ["1"]
    assert removed == ["2", "3"]
    assert details["groups"] == 1
    assert parse_forget_text("") == ([], [], {})


def test_prune_summary() -> None:
    prune = parse_prune_output(['{"message_type":"summary","data_removed":4096}'], [])
    assert prune["data_removed"] == 4096
    assert parse_prune_output([], []) == {}


def test_restore_output() -> None:
    summary = parse_restore_output(
        '{"message_type":"summary","total_files":4,"files_restored":4,'
        '"total_bytes":2048,"bytes_restored":2048}'
    )
    assert summary["files_restored"] == 4
    assert summary["bytes_restored"] == 2048
    assert parse_restore_output("nope") == {}


def test_stats_parsing() -> None:
    stats = parse_stats_text('{"total_size":100,"total_file_count":5,"compression_ratio":1.8}')
    assert stats.total_size == 100
    assert stats.total_file_count == 5
    assert stats.compression_ratio == 1.8
    assert parse_stats_text("").total_size is None
