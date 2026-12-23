"""Typed, hardened wrapper around the restic CLI."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ironclad.engines.base import (
    BackupSummary,
    Capabilities,
    CheckResult,
    EngineError,
    ForgetResult,
    LockInfo,
    LsEntry,
    Outcome,
    PruneResult,
    RestoreResult,
    SnapshotsResult,
    StatsResult,
)
from ironclad.engines.restic import parsers
from ironclad.engines.restic.capabilities import probe_capabilities
from ironclad.engines.restic.exit_codes import classify
from ironclad.security.secrets import redactor
from ironclad.security.subprocess_runner import RunResult, build_env, run

EventCallback = Callable[[dict[str, Any]], None]
StartCallback = Callable[[int], None]

VALID_OVERWRITE_MODES = {"never", "if-changed", "if-newer", "always"}
KEEP_FLAGS = (
    "keep_last",
    "keep_hourly",
    "keep_daily",
    "keep_weekly",
    "keep_monthly",
    "keep_yearly",
)


class ResticAdapter:
    """All restic invocations for one repository pass through this class."""

    def __init__(
        self,
        restic_bin: str,
        location: str,
        password: str,
        *,
        capabilities: Capabilities | None = None,
        progress_fps: float = 0.5,
        cache_dir: Path | None = None,
        scratch_dir: Path | None = None,
        verbose: bool = False,
    ) -> None:
        self.restic_bin = restic_bin
        self.location = location
        self._password = password
        self.capabilities = capabilities
        self.progress_fps = progress_fps
        self.cache_dir = cache_dir
        self.scratch_dir = scratch_dir
        self.verbose = verbose
        redactor.register(password)

    # -- capability -----------------------------------------------------
    def probe(self) -> Capabilities:
        if self.capabilities is None:
            self.capabilities = probe_capabilities(self.restic_bin)
        return self.capabilities

    # -- execution ------------------------------------------------------
    @contextmanager
    def _password_file(self) -> Iterator[Path]:
        directory = self.scratch_dir or Path(tempfile.gettempdir())
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, raw = tempfile.mkstemp(prefix=".restic-pass-", dir=str(directory))
        path = Path(raw)
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, (self._password + "\n").encode("utf-8"))
            os.close(fd)
            yield path
        finally:
            path.unlink(missing_ok=True)

    def _base_env(self, password_file: Path) -> dict[str, str]:
        extra = {
            "RESTIC_REPOSITORY": self.location,
            "RESTIC_PASSWORD_FILE": str(password_file),
            "RESTIC_PROGRESS_FPS": str(self.progress_fps),
        }
        if self.cache_dir is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            extra["RESTIC_CACHE_DIR"] = str(self.cache_dir)
        return build_env(extra)

    def _run(
        self,
        args: Sequence[str],
        *,
        timeout: float,
        on_stdout: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
        on_start: StartCallback | None = None,
    ) -> tuple[RunResult, Path]:
        with self._password_file() as password_file:
            argv = [self.restic_bin, *args]
            result = run(
                argv,
                env=self._base_env(password_file),
                timeout=timeout,
                on_stdout=on_stdout,
                on_stderr=on_stderr,
                on_start=on_start,
            )
        return result, password_file

    def _outcome(self, result: RunResult, operation: str) -> Outcome:
        if result.timed_out:
            return Outcome.TIMED_OUT
        return classify(
            result.returncode,
            operation=operation,
            capabilities=self.capabilities,
            stderr=result.stderr_tail,
        )

    # -- commands -------------------------------------------------------
    def init_repository(self) -> dict[str, Any]:
        args = ["init"]
        if self.probe().version.at_least(0, 16):
            args.append("--json")
        result, _ = self._run(args, timeout=300)
        outcome = self._outcome(result, "init")
        if outcome is not Outcome.SUCCEEDED:
            raise EngineError(
                f"restic init failed ({outcome}): {result.stderr_tail[:500]}",
                code=outcome.value,
            )
        return {"repository": self.location, "output": result.stdout_tail[:2000]}

    def cat_config(self) -> dict[str, Any]:
        import json

        args = ["cat", "config", "--no-lock"]
        result, _ = self._run(args, timeout=60)
        if result.returncode != 0:
            raise EngineError(
                f"cannot read repository config: {result.stderr_tail[:500]}",
                code=self._outcome(result, "cat_config").value,
            )
        try:
            payload: dict[str, Any] = json.loads(result.stdout_tail)
            return payload
        except ValueError as exc:
            raise EngineError("repository config is not valid JSON", code="PARSE_ERROR") from exc

    def backup(
        self,
        paths: list[str],
        *,
        tags: list[str],
        exclude_patterns: list[str] | None = None,
        include_patterns: list[str] | None = None,
        one_file_system: bool = False,
        follow_symlinks: bool = False,
        host: str | None = None,
        timeout: float = 21600,
        on_progress: EventCallback | None = None,
        on_start: StartCallback | None = None,
        dry_run: bool = False,
    ) -> BackupSummary:
        args = ["backup", "--json", "--group-by", "paths,tags"]
        for tag in tags:
            args += ["--tag", tag]
        for pattern in exclude_patterns or []:
            args += ["--exclude", pattern]
        for pattern in include_patterns or []:
            args += ["--include", pattern]
        if one_file_system:
            args.append("--one-file-system")
        if follow_symlinks:
            args.append("--follow")
        if host:
            args += ["--host", host]
        if dry_run:
            args.append("--dry-run")
        args.append("--")
        args.extend(paths)

        def handle(line: str) -> None:
            if on_progress is None:
                return
            import json

            try:
                event = json.loads(line)
            except ValueError:
                return
            if isinstance(event, dict):
                on_progress(event)

        result, _ = self._run(
            args, timeout=timeout, on_stdout=handle, on_start=on_start
        )
        summary = parsers.parse_backup_summary(result.stdout_lines)
        outcome = self._outcome(result, "backup")
        return BackupSummary(
            snapshot_id=summary.get("snapshot_id"),
            files_new=int(summary.get("files_new") or 0),
            files_changed=int(summary.get("files_changed") or 0),
            files_unmodified=int(summary.get("files_unmodified") or 0),
            data_added_bytes=int(summary.get("data_added") or 0),
            total_files_processed=int(summary.get("total_files_processed") or 0),
            total_bytes_processed=int(summary.get("total_bytes_processed") or 0),
            duration_seconds=float(summary.get("total_duration") or result.duration_seconds),
            outcome=outcome,
            exit_code=result.returncode or 0,
            error_message=result.stderr_tail[-2000:],
        )

    def snapshots(
        self,
        *,
        tags: list[str] | None = None,
        host: str | None = None,
        paths: list[str] | None = None,
    ) -> SnapshotsResult:
        args = ["snapshots", "--json", "--no-lock"]
        for tag in tags or []:
            args += ["--tag", tag]
        if host:
            args += ["--host", host]
        for path in paths or []:
            args += ["--path", path]
        result, _ = self._run(args, timeout=300)
        outcome = self._outcome(result, "snapshots")
        if outcome is Outcome.SUCCEEDED:
            return SnapshotsResult(
                snapshots=parsers.parse_snapshots_text(result.stdout_tail), outcome=outcome
            )
        return SnapshotsResult(snapshots=[], outcome=outcome, error=result.stderr_tail[-2000:])

    def ls(self, snapshot_id: str, path: str | None = None, *, limit: int = 5000) -> tuple[list[LsEntry], bool]:
        entries: list[LsEntry] = []
        truncated_flag = {"value": False}

        def handle(line: str) -> None:
            import json

            if len(entries) >= limit:
                truncated_flag["value"] = True
                return
            try:
                obj = json.loads(line)
            except ValueError:
                return
            if not isinstance(obj, dict) or obj.get("struct_type") != "node":
                return
            entries.append(
                LsEntry(
                    path=str(obj.get("path", "")),
                    name=str(obj.get("name", "")),
                    type=str(obj.get("type", "file")),
                    size=int(obj.get("size") or 0),
                    mode=str(obj.get("mode", "")),
                    mtime=str(obj.get("mtime", "")),
                )
            )

        args = ["ls", "--json", "--no-lock", snapshot_id]
        if path:
            args += ["--", path]
        result, _ = self._run(args, timeout=300, on_stdout=handle)
        outcome = self._outcome(result, "ls")
        if outcome is not Outcome.SUCCEEDED and not entries:
            raise EngineError(
                f"restic ls failed ({outcome}): {result.stderr_tail[:500]}", code=outcome.value
            )
        return entries, truncated_flag["value"]

    def check(
        self,
        *,
        read_data_subset: str | None = None,
        read_data: bool = False,
        timeout: float = 21600,
    ) -> CheckResult:
        args = ["check", "--json", "--no-lock"]
        if read_data:
            args.append("--read-data")
        elif read_data_subset:
            args.append(f"--read-data-subset={read_data_subset}")
        result, _ = self._run(args, timeout=timeout)
        errors, broken, suggest, details = parsers.parse_check_output(
            result.stdout_lines, result.stderr_lines
        )
        outcome = self._outcome(result, "check")
        if outcome is Outcome.SUCCEEDED and errors:
            outcome = Outcome.FAILED
        return CheckResult(
            outcome=outcome,
            exit_code=result.returncode or 0,
            errors=errors[:200],
            broken_packs=broken,
            suggest_repair_index=suggest,
            duration_seconds=result.duration_seconds,
            details=details,
        )

    def stats(self, snapshot_ids: list[str] | None = None) -> StatsResult:
        args = ["stats", "--json", "--no-lock", "--mode", "restore-size"]
        args += snapshot_ids or []
        result, _ = self._run(args, timeout=600)
        if result.returncode != 0:
            return StatsResult()
        return parsers.parse_stats_text(result.stdout_tail)

    def forget(
        self,
        policy: dict[str, Any],
        *,
        job_tag: str,
        dry_run: bool,
        timeout: float = 600,
    ) -> ForgetResult:
        args = ["forget", "--json", "--group-by", "paths,tags", "--tag", job_tag]
        if dry_run:
            args.append("--dry-run")
        for flag in KEEP_FLAGS:
            if policy.get(flag):
                args += [f"--{flag.replace('_', '-')}", str(int(policy[flag]))]
        if policy.get("keep_within"):
            args += ["--keep-within", str(policy["keep_within"])]
        result, _ = self._run(args, timeout=timeout)
        kept, removed, details = parsers.parse_forget_text(result.stdout_tail)
        return ForgetResult(
            outcome=self._outcome(result, "forget"),
            exit_code=result.returncode or 0,
            kept=kept,
            removed=removed,
            details=details,
        )

    def prune(self, *, timeout: float = 21600) -> PruneResult:
        args = ["prune", "--json"]
        result, _ = self._run(args, timeout=timeout)
        details = parsers.parse_prune_output(result.stdout_lines, result.stderr_lines)
        reclaimed = details.get("bytes_freed") or details.get("data_removed")
        if reclaimed is None and isinstance(details.get("bytes"), dict):
            reclaimed = details["bytes"].get("remove")
        return PruneResult(
            outcome=self._outcome(result, "prune"),
            exit_code=result.returncode or 0,
            reclaimed_bytes=int(reclaimed) if isinstance(reclaimed, int) else None,
            details=details,
        )

    def restore(
        self,
        *,
        snapshot_id: str,
        target: str,
        overwrite: str = "never",
        subpath: str | None = None,
        include_patterns: list[str] | None = None,
        exclude_patterns: list[str] | None = None,
        delete: bool = False,
        verify: bool = True,
        sparse: bool = True,
        dry_run: bool = False,
        ownership_by_name: bool = False,
        timeout: float = 21600,
        on_progress: EventCallback | None = None,
    ) -> RestoreResult:
        if overwrite not in VALID_OVERWRITE_MODES:
            raise EngineError(f"invalid overwrite mode: {overwrite}", code="VALIDATION")
        if delete and not (include_patterns or exclude_patterns):
            raise EngineError(
                "--delete requires --include or --exclude patterns",
                code="VALIDATION",
                hint="Restrict the scope before deleting extraneous files.",
            )
        snapshot_spec = f"{snapshot_id}:{subpath.lstrip('/')}" if subpath else snapshot_id
        args = [
            "restore",
            "--json",
            "--target",
            target,
            "--overwrite",
            overwrite,
        ]
        if verify and not dry_run:
            # restic rejects --dry-run together with --verify.
            args.append("--verify")
        if sparse:
            args.append("--sparse")
        if delete:
            args.append("--delete")
        if dry_run:
            args.append("--dry-run")
        if ownership_by_name and self.probe().version.at_least(0, 20):
            args.append("--ownership-by-name")
        for pattern in include_patterns or []:
            args += ["--include", pattern]
        for pattern in exclude_patterns or []:
            args += ["--exclude", pattern]
        args += ["--", snapshot_spec]

        def handle(line: str) -> None:
            if on_progress is None:
                return
            import json

            try:
                event = json.loads(line)
            except ValueError:
                return
            if isinstance(event, dict):
                on_progress(event)

        result, _ = self._run(args, timeout=timeout, on_stdout=handle)
        details = parsers.parse_restore_output(result.stdout_tail)
        return RestoreResult(
            outcome=self._outcome(result, "restore"),
            exit_code=result.returncode or 0,
            files_restored=int(details.get("files_restored") or 0),
            files_skipped=int(details.get("files_skipped") or 0),
            bytes_restored=int(details.get("bytes_restored") or 0),
            duration_seconds=result.duration_seconds,
            details=details,
        )

    def locks(self) -> list[LockInfo]:
        result, _ = self._run(["list", "locks"], timeout=120)
        if result.returncode != 0:
            return []
        details: list[str] = []
        ids = [line.strip() for line in result.stdout_tail.splitlines() if line.strip()]
        for lock_id in ids[:100]:
            cat, _ = self._run(["cat", "lock", lock_id], timeout=60)
            details.append(cat.stdout_tail)
        raw = parsers.parse_locks(result.stdout_tail, details)
        return [
            LockInfo(
                id=item["id"],
                time=str(item.get("time") or ""),
                hostname=str(item.get("hostname") or ""),
                username=str(item.get("username") or ""),
                pid=item.get("pid") if isinstance(item.get("pid"), int) else None,
            )
            for item in raw
        ]

    def unlock(self, *, remove_all: bool = False) -> None:
        args = ["unlock"]
        if remove_all:
            args.append("--remove-all")
        result, _ = self._run(args, timeout=300)
        outcome = self._outcome(result, "unlock")
        if outcome is not Outcome.SUCCEEDED:
            raise EngineError(
                f"restic unlock failed ({outcome}): {result.stderr_tail[:500]}", code=outcome.value
            )
