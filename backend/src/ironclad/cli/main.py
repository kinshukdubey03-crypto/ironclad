"""IRONCLAD command line interface. Shares the service layer with the API."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from rich.table import Table

from ironclad import __version__
from ironclad.config import Settings, prepare_runtime_dirs
from ironclad.engines.base import EngineError
from ironclad.locking.locks import LockBusy
from ironclad.security.secrets import CredentialError
from ironclad.services.context import build_context
from ironclad.services.registry import Services, build_services

app = typer.Typer(
    name="ironclad",
    help="IRONCLAD — Linux backup and disaster recovery built on restic.",
    no_args_is_help=True,
    add_completion=False,
)
repos_app = typer.Typer(help="Manage repositories.", no_args_is_help=True)
jobs_app = typer.Typer(help="Manage backup jobs.", no_args_is_help=True)
snapshots_app = typer.Typer(help="Inspect snapshots.", no_args_is_help=True)
restore_app = typer.Typer(help="Preview and run restores.", no_args_is_help=True)
retention_app = typer.Typer(help="Preview and apply retention.", no_args_is_help=True)
schedule_app = typer.Typer(help="Manage systemd schedules.", no_args_is_help=True)
findings_app = typer.Typer(help="Inspect health findings.", no_args_is_help=True)
app.add_typer(repos_app, name="repos")
app.add_typer(jobs_app, name="jobs")
app.add_typer(snapshots_app, name="snapshots")
app.add_typer(restore_app, name="restore")
app.add_typer(retention_app, name="retention")
app.add_typer(schedule_app, name="schedule")
app.add_typer(findings_app, name="findings")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_PARTIAL = 3
EXIT_CONFIRM = 4
EXIT_REPO_MISSING = 10
EXIT_LOCKED = 11
EXIT_AUTH = 12


@dataclass
class CliState:
    settings: Settings
    json: bool
    quiet: bool
    services: Services | None = None

    @property
    def svc(self) -> Services:
        if self.services is None:
            prepare_runtime_dirs(self.settings)
            context = build_context(self.settings)
            self.services = build_services(context)
        return self.services


state = CliState(Settings(), json=False, quiet=False)
console = Console()


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    config_dir: Path | None = typer.Option(None, "--config-dir", help="Override the config directory."),
    data_dir: Path | None = typer.Option(None, "--data-dir", help="Override the data directory."),
    as_json: bool = typer.Option(False, "--json", help="Emit machine-readable JSON."),
    quiet: bool = typer.Option(False, "--quiet", help="Only print errors."),
    no_color: bool = typer.Option(False, "--no-color", help="Disable colour output."),
    version: bool = typer.Option(False, "--version", help="Print the version and exit."),
) -> None:
    global state
    if no_color:
        console.no_color = True
    if version:
        typer.echo(f"IRONCLAD {__version__}")
        raise typer.Exit(EXIT_OK)
    if ctx.invoked_subcommand is None:
        typer.echo(ctx.get_help())
        raise typer.Exit(EXIT_USAGE)
    overrides: dict[str, Any] = {}
    if config_dir:
        overrides["config_dir"] = config_dir
    if data_dir:
        overrides["data_dir"] = data_dir
    settings = Settings(**overrides)
    state = CliState(settings=settings, json=as_json, quiet=quiet)


def _emit(data: Any) -> None:
    if state.json:
        typer.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        return
    if state.quiet:
        return
    if isinstance(data, str):
        console.print(data)
    elif isinstance(data, list):
        for item in data:
            console.print(item)
    else:
        for key, value in data.items():
            console.print(f"[bold]{key}[/bold]: {value}")


def _exit_code(exc: Exception) -> int:
    if isinstance(exc, LockBusy):
        return EXIT_LOCKED
    if isinstance(exc, EngineError):
        mapping = {
            "REPOSITORY_NOT_FOUND": EXIT_REPO_MISSING,
            "REPOSITORY_LOCKED": EXIT_LOCKED,
            "INVALID_CREDENTIALS": EXIT_AUTH,
            "VALIDATION": EXIT_USAGE,
        }
        return mapping.get(exc.code, EXIT_ERROR)
    if isinstance(exc, CredentialError):
        return EXIT_AUTH
    if isinstance(exc, LookupError):
        return EXIT_ERROR
    if isinstance(exc, (ValueError, FileNotFoundError)):
        return EXIT_USAGE
    return EXIT_ERROR


def _fail(exc: Exception) -> None:
    if state.json:
        typer.echo(json.dumps({"error": {"type": type(exc).__name__, "message": str(exc)}}))
    else:
        console.print(f"[bold red]error:[/bold red] {exc}", highlight=False)
    raise typer.Exit(_exit_code(exc))


def _table(title: str, columns: list[str], rows: list[list[Any]]) -> None:
    if state.json or state.quiet:
        return
    table = Table(title=title)
    for column in columns:
        table.add_column(column)
    for row in rows:
        table.add_row(*[str(cell) if cell is not None else "" for cell in row])
    console.print(table)


# -- top level ----------------------------------------------------------
@app.command()
def init_auth() -> None:
    """Create the bootstrap admin token if it does not exist."""
    try:
        prepare_runtime_dirs(state.settings)
        from ironclad.security.auth import AuthManager

        auth = AuthManager(state.settings)
        existed = auth.bootstrap_token_exists()
        token = auth.ensure_bootstrap_token()
        path = state.settings.token_path
        if state.json:
            typer.echo(json.dumps({"token_path": str(path), "created": not existed}))
        elif existed:
            console.print(f"Bootstrap token already exists at {path} (mode 0600).")
            console.print("Its value is not printed again. Use it to create a session.")
        else:
            console.print(f"Created bootstrap token at {path} (mode 0600).")
            console.print("Store it safely. It is shown only once:")
            typer.echo(token)
    except Exception as exc:
        _fail(exc)


@app.command()
def serve(
    host: str = typer.Option(None, "--host", help="Bind address. Loopback by default."),
    port: int = typer.Option(None, "--port", help="Bind port."),
    allow_remote_bind: bool = typer.Option(False, "--allow-remote-bind"),
) -> None:
    """Run the API server and serve the built dashboard."""
    try:
        overrides: dict[str, Any] = {}
        if host:
            overrides["host"] = host
        if port:
            overrides["port"] = port
        if allow_remote_bind:
            overrides["allow_remote_bind"] = True
        settings = Settings(**overrides)
        prepare_runtime_dirs(settings)
        from ironclad.api.app import create_app

        context = build_context(settings)
        # Create the token before the bind check: a remote bind requires an
        # existing token, and there is no other safe way to make the first one.
        context.auth.ensure_bootstrap_token()
        settings.validate_bind()
        if not state.json and not state.quiet:
            console.print(f"IRONCLAD {__version__} listening on http://{settings.host}:{settings.port}")
            console.print(f"Bootstrap token: {settings.token_path}")
        import uvicorn

        uvicorn.run(
            create_app(services=build_services(context), settings=settings),
            host=settings.host,
            port=settings.port,
            log_level=settings.log_level.lower(),
        )
    except Exception as exc:
        _fail(exc)


@app.command()
def status() -> None:
    """Show overall readiness and recent runs."""
    try:
        data = state.svc.overview.build()
        if state.json:
            typer.echo(json.dumps(data, indent=2, default=str))
            return
        readiness = data["readiness"]
        console.print(f"[bold]IRONCLAD[/bold] {__version__} — posture [bold]{readiness['posture']}[/bold]")
        console.print(
            f"Jobs: {readiness['jobs_total']} total, {readiness['jobs_enabled']} enabled, "
            f"{readiness['jobs_verified_recoverable']} verified recoverable"
        )
        console.print(f"Findings: {readiness['critical_findings']} critical, {readiness['warning_findings']} warning")
        _table(
            "Recent runs",
            ["job", "status", "started", "snapshot", "files"],
            [
                [r["job_id"], r["status"], r["started_at"], r["snapshot_short_id"], r["files_processed"]]
                for r in data["recent_runs"]
            ],
        )
        _table(
            "Repositories",
            ["name", "state", "snapshots", "location"],
            [
                [r["name"], r["availability_state"], r["snapshot_count"], r["location"]]
                for r in data["repositories"]
            ],
        )
    except Exception as exc:
        _fail(exc)


@app.command()
def doctor(strict: bool = typer.Option(False, "--strict")) -> None:
    """Run environment and security diagnostics."""
    try:
        result = state.svc.doctor.run()
        result["version"] = __version__
        if state.json:
            typer.echo(json.dumps(result, indent=2))
        else:
            _table(
                "IRONCLAD doctor",
                ["check", "status", "detail", "hint"],
                [[c["id"], c["status"], c["detail"], c["hint"]] for c in result["checks"]],
            )
            console.print(f"Overall: [bold]{result['status']}[/bold]")
        raise typer.Exit(
            0
            if result["status"] == "OK"
            else (1 if strict and result["failures"] else 0)
            if result["failures"]
            else 0
        )
    except typer.Exit:
        raise
    except Exception as exc:
        _fail(exc)


# -- repositories -------------------------------------------------------
@repos_app.command("list")
def repos_list() -> None:
    try:
        repos = state.svc.repositories.list_all()
        if state.json:
            typer.echo(json.dumps([_repo_dict(r) for r in repos], indent=2, default=str))
            return
        _table(
            "Repositories",
            ["id", "name", "state", "initialized", "snapshots", "location"],
            [[r.id, r.name, r.availability_state, r.is_initialized, r.snapshot_count, r.location] for r in repos],
        )
    except Exception as exc:
        _fail(exc)


def _repo_dict(repo: Any) -> dict[str, Any]:
    return {
        "id": repo.id,
        "name": repo.name,
        "location": repo.location,
        "availability_state": repo.availability_state,
        "is_initialized": repo.is_initialized,
        "snapshot_count": repo.snapshot_count,
        "credential_type": repo.credential_type,
        "credential_ref": repo.credential_ref,
    }


@repos_app.command("add")
def repos_add(
    name: str = typer.Argument(...),
    location: str = typer.Option(..., "--location", help="Absolute repository path."),
    credential_file: Path | None = typer.Option(None, "--credential-file", help="Mode 0600 password file."),
    env_var: str | None = typer.Option(None, "--env-var", help="Environment variable holding the password."),
    sentinel_required: bool = typer.Option(False, "--sentinel-required"),
    no_init: bool = typer.Option(False, "--no-init"),
) -> None:
    """Add a local repository and initialise it with restic."""
    try:
        if bool(credential_file) == bool(env_var):
            raise ValueError("pass exactly one of --credential-file or --env-var")
        repo = state.svc.repositories.create(
            name=name,
            location=location,
            credential_type="password_file" if credential_file else "env_var",
            credential_ref=str(credential_file) if credential_file else str(env_var),
            sentinel_required=sentinel_required,
            initialize=not no_init,
            actor="cli",
        )
        _emit({"id": repo.id, "name": repo.name, "state": repo.availability_state})
    except Exception as exc:
        _fail(exc)


@repos_app.command("init")
def repos_init(repo_id: str) -> None:
    try:
        repo = state.svc.repositories.init(repo_id, actor="cli")
        _emit({"id": repo.id, "state": repo.availability_state})
    except Exception as exc:
        _fail(exc)


@repos_app.command("probe")
def repos_probe(repo_id: str) -> None:
    try:
        repo = state.svc.repositories.probe(repo_id, actor="cli")
        _emit(_repo_dict(repo))
    except Exception as exc:
        _fail(exc)


@repos_app.command("locks")
def repos_locks(repo_id: str) -> None:
    try:
        locks = state.svc.repositories.locks(repo_id)
        if state.json:
            typer.echo(json.dumps(locks, indent=2))
            return
        _table(
            "Repository locks",
            ["id", "time", "host", "pid"],
            [[lock["id"], lock["time"], lock["hostname"], lock["pid"]] for lock in locks],
        )
    except Exception as exc:
        _fail(exc)


@repos_app.command("unlock")
def repos_unlock(
    repo_id: str,
    confirm: bool = typer.Option(False, "--confirm", help="Required. Confirms no run is active."),
    remove_all: bool = typer.Option(False, "--remove-all"),
) -> None:
    try:
        if not confirm:
            raise ValueError("unlock requires --confirm")
        state.svc.repositories.unlock(repo_id, confirm=True, remove_all=remove_all, actor="cli")
        _emit({"unlocked": True})
    except Exception as exc:
        _fail(exc)


@repos_app.command("remove")
def repos_remove(repo_id: str, confirm: bool = typer.Option(False, "--confirm")) -> None:
    try:
        if not confirm:
            raise ValueError("removing a repository record requires --confirm")
        state.svc.repositories.delete(repo_id, confirm=True, actor="cli")
        _emit({"deleted": True, "repository_data_deleted": False})
    except Exception as exc:
        _fail(exc)


# -- jobs ---------------------------------------------------------------
@jobs_app.command("list")
def jobs_list() -> None:
    try:
        jobs = state.svc.jobs.list_all()
        if state.json:
            typer.echo(json.dumps([_job_dict(j) for j in jobs], indent=2, default=str))
            return
        _table(
            "Backup jobs",
            ["id", "name", "enabled", "schedule", "assurance", "last success"],
            [[j.id, j.name, j.enabled, j.schedule_kind, j.verification_state, j.last_full_success_at] for j in jobs],
        )
    except Exception as exc:
        _fail(exc)


def _job_dict(job: Any) -> dict[str, Any]:
    return {
        "id": job.id,
        "name": job.name,
        "repository_id": job.repository_id,
        "source_paths": job.source_paths,
        "enabled": job.enabled,
        "schedule_kind": job.schedule_kind,
        "schedule_expr": job.schedule_expr,
        "verification_state": job.verification_state,
        "last_full_success_at": job.last_full_success_at,
        "retention_policy": job.retention_policy,
    }


@jobs_app.command("show")
def jobs_show(job_id: str) -> None:
    try:
        _emit(_job_dict(state.svc.jobs.get(job_id)))
    except Exception as exc:
        _fail(exc)


@jobs_app.command("create")
def jobs_create(
    name: str = typer.Argument(...),
    repo_id: str = typer.Option(..., "--repo", help="Repository id."),
    path: list[str] = typer.Option(..., "--path", help="Absolute source path (repeatable)."),
    exclude: list[str] = typer.Option([], "--exclude"),
    include: list[str] = typer.Option([], "--include"),
    tag: list[str] = typer.Option([], "--tag"),
    schedule: str = typer.Option("manual", "--schedule", help="manual|hourly|daily|weekly|custom"),
    schedule_expr: str | None = typer.Option(None, "--schedule-expr"),
    rpo_seconds: int | None = typer.Option(None, "--rpo-seconds"),
    verify_days: int | None = typer.Option(None, "--verify-days"),
    drill_days: int | None = typer.Option(None, "--drill-days"),
    description: str = typer.Option("", "--description"),
) -> None:
    """Create a backup job."""
    try:
        job = state.svc.jobs.create(
            name=name,
            repository_id=repo_id,
            source_paths=path,
            description=description,
            exclude_patterns=exclude,
            include_patterns=include,
            tags=tag,
            schedule_kind=schedule,
            schedule_expr=schedule_expr,
            schedule_enabled=schedule != "manual",
            rpo_target_seconds=rpo_seconds,
            verification_interval_seconds=verify_days * 86400 if verify_days else None,
            restore_drill_interval_seconds=drill_days * 86400 if drill_days else None,
            actor="cli",
        )
        _emit({"id": job.id, "name": job.name})
    except Exception as exc:
        _fail(exc)


@jobs_app.command("edit")
def jobs_edit(
    job_id: str,
    name: str | None = typer.Option(None, "--name"),
    description: str | None = typer.Option(None, "--description"),
    exclude: list[str] | None = typer.Option(None, "--exclude"),
    schedule: str | None = typer.Option(None, "--schedule"),
    schedule_expr: str | None = typer.Option(None, "--schedule-expr"),
    rpo_seconds: int | None = typer.Option(None, "--rpo-seconds"),
) -> None:
    try:
        changes: dict[str, Any] = {}
        for key, value in {
            "name": name,
            "description": description,
            "exclude_patterns": exclude,
            "schedule_kind": schedule,
            "schedule_expr": schedule_expr,
            "rpo_target_seconds": rpo_seconds,
        }.items():
            if value is not None:
                changes[key] = value
        if not changes:
            raise ValueError("no changes given")
        job = state.svc.jobs.update(job_id, changes, actor="cli")
        _emit(_job_dict(job))
    except Exception as exc:
        _fail(exc)


@jobs_app.command("run")
def jobs_run(
    job_id: str,
    trigger: str = typer.Option("cli", "--trigger", help="manual|scheduled|cli"),
) -> None:
    """Run a backup job and wait for the result."""
    try:
        run = state.svc.backups.run_now(job_id, trigger=trigger, actor="cli")
        _emit(
            {
                "run_id": run.id,
                "status": run.status,
                "exit_code": run.exit_code,
                "snapshot_id": run.snapshot_id,
                "files": run.total_files_processed,
                "error": run.error_message,
            }
        )
        if run.status == "PARTIAL_SUCCESS":
            raise typer.Exit(EXIT_PARTIAL)
        if run.status != "SUCCEEDED":
            raise typer.Exit(EXIT_ERROR)
    except typer.Exit:
        raise
    except Exception as exc:
        _fail(exc)


@jobs_app.command("enable")
def jobs_enable(job_id: str) -> None:
    try:
        _emit({"id": state.svc.jobs.set_enabled(job_id, True, actor="cli").id, "enabled": True})
    except Exception as exc:
        _fail(exc)


@jobs_app.command("disable")
def jobs_disable(job_id: str) -> None:
    try:
        _emit({"id": state.svc.jobs.set_enabled(job_id, False, actor="cli").id, "enabled": False})
    except Exception as exc:
        _fail(exc)


@jobs_app.command("delete")
def jobs_delete(job_id: str, confirm: bool = typer.Option(False, "--confirm")) -> None:
    try:
        if not confirm:
            raise ValueError("deleting a job requires --confirm")
        state.svc.jobs.delete(job_id, confirm=True, actor="cli")
        _emit({"deleted": True, "repository_data_deleted": False})
    except Exception as exc:
        _fail(exc)


@jobs_app.command("history")
def jobs_history(job_id: str, limit: int = typer.Option(20, "--limit")) -> None:
    try:
        runs = state.svc.jobs.runs(job_id, limit=limit)
        if state.json:
            payload = [
                {
                    "id": r.id,
                    "status": r.status,
                    "exit_code": r.exit_code,
                    "snapshot_id": r.snapshot_id,
                    "started_at": r.started_at,
                    "ended_at": r.ended_at,
                    "error_code": r.error_code,
                }
                for r in runs
            ]
            typer.echo(json.dumps(payload, indent=2, default=str))
            return
        _table(
            "Run history",
            ["id", "status", "started", "exit", "snapshot", "files"],
            [[r.id, r.status, r.started_at, r.exit_code, r.snapshot_short_id, r.total_files_processed] for r in runs],
        )
    except Exception as exc:
        _fail(exc)


# -- snapshots ----------------------------------------------------------
@snapshots_app.command("list")
def snapshots_list(
    repo_id: str = typer.Option(..., "--repo"),
    job_id: str | None = typer.Option(None, "--job"),
    limit: int = typer.Option(50, "--limit"),
) -> None:
    try:
        snaps = state.svc.snapshots.list_for_repo(repo_id, job_id=job_id, limit=limit)
        if state.json:
            typer.echo(json.dumps(snaps, indent=2, default=str))
            return
        _table(
            "Snapshots",
            ["id", "time", "assurance", "host", "paths"],
            [[s["short_id"], s["time"], s["assurance"], s["hostname"], ", ".join(s["paths"])] for s in snaps],
        )
    except Exception as exc:
        _fail(exc)


@snapshots_app.command("show")
def snapshots_show(snapshot_id: str, repo_id: str = typer.Option(..., "--repo")) -> None:
    try:
        _emit(state.svc.snapshots.get(repo_id, snapshot_id))
    except Exception as exc:
        _fail(exc)


@snapshots_app.command("ls")
def snapshots_ls(
    snapshot_id: str,
    repo_id: str = typer.Option(..., "--repo"),
    path: str | None = typer.Option(None, "--path"),
    limit: int = typer.Option(200, "--limit"),
) -> None:
    try:
        result = state.svc.snapshots.browse(repo_id, snapshot_id, path=path, limit=limit)
        if state.json:
            typer.echo(json.dumps(result, indent=2, default=str))
            return
        _table(
            "Snapshot contents",
            ["type", "size", "mode", "path"],
            [[e["type"], e["size"], e["mode"], e["path"]] for e in result["entries"]],
        )
    except Exception as exc:
        _fail(exc)


@snapshots_app.command("find")
def snapshots_find(
    pattern: str,
    repo_id: str = typer.Option(..., "--repo"),
    snapshot_id: str = typer.Option("latest", "--snapshot"),
) -> None:
    """Search snapshot paths for a substring (metadata scan, not full find)."""
    try:
        result = state.svc.snapshots.browse(repo_id, snapshot_id, limit=1000)
        matches = [e for e in result["entries"] if pattern.lower() in e["path"].lower()]
        typer.echo(json.dumps(matches, indent=2, default=str) if state.json else "\n".join(e["path"] for e in matches))
    except Exception as exc:
        _fail(exc)


# -- verification -------------------------------------------------------
@app.command()
def verify(
    repo_id: str = typer.Option(..., "--repo"),
    mode: str = typer.Option("metadata", "--mode", help="metadata|read_data_subset|read_data_full"),
    subset: str | None = typer.Option(None, "--subset", help="e.g. 1/10"),
    job_id: str | None = typer.Option(None, "--job"),
) -> None:
    """Check a repository for structural or data errors."""
    try:
        verification = state.svc.verification.run_check(
            repo_id=repo_id, mode=mode, subset=subset, job_id=job_id, actor="cli"
        )
        _emit(
            {
                "id": verification.id,
                "status": verification.status,
                "errors": verification.errors_found_count,
                "broken_packs": verification.broken_packs,
            }
        )
        if verification.status != "PASSED":
            raise typer.Exit(EXIT_ERROR)
    except typer.Exit:
        raise
    except Exception as exc:
        _fail(exc)


@app.command("restore-test")
def restore_test(
    repo_id: str = typer.Option(..., "--repo"),
    snapshot_id: str = typer.Option(..., "--snapshot"),
    job_id: str | None = typer.Option(None, "--job"),
    canary: list[str] = typer.Option([], "--canary", help="Optional path to restore and hash."),
) -> None:
    """Restore into an isolated temp dir and hash the result."""
    try:
        drill = state.svc.verification.restore_drill(
            repo_id=repo_id,
            snapshot_id=snapshot_id,
            job_id=job_id,
            canary_paths=canary or None,
            comparison_mode="restic_verify_only",
            actor="cli",
        )
        _emit(
            {
                "id": drill.id,
                "status": drill.status,
                "files_checked": drill.files_checked,
                "mismatches": drill.mismatches_count,
                "temp_dir_cleaned": drill.temp_dir_cleaned,
            }
        )
        if drill.status != "PASSED":
            raise typer.Exit(EXIT_ERROR)
    except typer.Exit:
        raise
    except Exception as exc:
        _fail(exc)


# -- restores -----------------------------------------------------------
@restore_app.command("preview")
def restore_preview(
    repo_id: str = typer.Option(..., "--repo"),
    snapshot_id: str = typer.Option(..., "--snapshot"),
    target: str = typer.Option(..., "--target"),
    overwrite: str = typer.Option("never", "--overwrite"),
    subpath: str | None = typer.Option(None, "--subpath"),
    include: list[str] = typer.Option([], "--include"),
    exclude: list[str] = typer.Option([], "--exclude"),
    delete: bool = typer.Option(False, "--delete"),
    verify: bool = typer.Option(True, "--verify/--no-verify"),
) -> None:
    try:
        result = state.svc.restores.preview(
            repository_id=repo_id,
            snapshot_id=snapshot_id,
            target_path=target,
            overwrite=overwrite,
            subpath=subpath,
            include_patterns=include,
            exclude_patterns=exclude,
            delete=delete,
            verify=verify,
            actor="cli",
        )
        _emit(
            {
                "operation_id": result["operation_id"],
                "preview_token": result["preview_token"],
                "conflicts": result["conflict_count"],
                "entries_matched": result["entries_matched"],
                "bytes_required": result["bytes_required"],
                "warnings": result["warnings"],
            }
        )
    except Exception as exc:
        _fail(exc)


@restore_app.command("execute")
def restore_execute(
    operation_id: str = typer.Option(..., "--operation"),
    token: str = typer.Option(..., "--token"),
    typed_target: str | None = typer.Option(None, "--typed-target"),
) -> None:
    try:
        operation = state.svc.restores.execute(
            operation_id=operation_id,
            preview_token=token,
            typed_target_path=typed_target,
            actor="cli",
        )
        _emit(
            {
                "id": operation.id,
                "status": operation.status,
                "files_restored": operation.files_restored,
                "bytes_restored": operation.bytes_restored,
                "verification_passed": operation.verification_passed,
            }
        )
        if operation.status != "SUCCEEDED":
            raise typer.Exit(EXIT_ERROR)
    except typer.Exit:
        raise
    except Exception as exc:
        _fail(exc)


# -- retention ----------------------------------------------------------
def _policy_options(
    keep_last: int | None,
    keep_hourly: int | None,
    keep_daily: int | None,
    keep_weekly: int | None,
    keep_monthly: int | None,
    keep_yearly: int | None,
    keep_within: str | None,
) -> dict[str, Any]:
    policy: dict[str, Any] = {}
    for key, value in {
        "keep_last": keep_last,
        "keep_hourly": keep_hourly,
        "keep_daily": keep_daily,
        "keep_weekly": keep_weekly,
        "keep_monthly": keep_monthly,
        "keep_yearly": keep_yearly,
        "keep_within": keep_within,
    }.items():
        if value is not None:
            policy[key] = value
    return policy


@retention_app.command("preview")
def retention_preview(
    repo_id: str = typer.Option(..., "--repo"),
    job_id: str = typer.Option(..., "--job"),
    keep_last: int | None = typer.Option(None, "--keep-last"),
    keep_daily: int | None = typer.Option(None, "--keep-daily"),
    keep_weekly: int | None = typer.Option(None, "--keep-weekly"),
    keep_monthly: int | None = typer.Option(None, "--keep-monthly"),
    keep_yearly: int | None = typer.Option(None, "--keep-yearly"),
    keep_hourly: int | None = typer.Option(None, "--keep-hourly"),
    keep_within: str | None = typer.Option(None, "--keep-within"),
    prune: bool = typer.Option(False, "--prune"),
) -> None:
    try:
        policy = _policy_options(
            keep_last, keep_hourly, keep_daily, keep_weekly, keep_monthly, keep_yearly, keep_within
        )
        _emit(
            state.svc.retention.preview(
                repo_id=repo_id, job_id=job_id, policy=policy, prune=prune, actor="cli"
            )
        )
    except Exception as exc:
        _fail(exc)


@retention_app.command("apply")
def retention_apply(
    repo_id: str = typer.Option(..., "--repo"),
    job_id: str = typer.Option(..., "--job"),
    token: str = typer.Option(..., "--token"),
    keep_last: int | None = typer.Option(None, "--keep-last"),
    keep_daily: int | None = typer.Option(None, "--keep-daily"),
    keep_weekly: int | None = typer.Option(None, "--keep-weekly"),
    keep_monthly: int | None = typer.Option(None, "--keep-monthly"),
    keep_yearly: int | None = typer.Option(None, "--keep-yearly"),
    keep_hourly: int | None = typer.Option(None, "--keep-hourly"),
    keep_within: str | None = typer.Option(None, "--keep-within"),
    prune: bool = typer.Option(False, "--prune"),
    allow_zero_keep: bool = typer.Option(False, "--allow-zero-keep"),
    confirm: bool = typer.Option(False, "--confirm"),
) -> None:
    try:
        policy = _policy_options(
            keep_last, keep_hourly, keep_daily, keep_weekly, keep_monthly, keep_yearly, keep_within
        )
        _emit(
            state.svc.retention.apply(
                repo_id=repo_id,
                job_id=job_id,
                policy=policy,
                prune=prune,
                preview_token=token,
                allow_zero_keep=allow_zero_keep,
                confirm=confirm,
                actor="cli",
            )
        )
    except Exception as exc:
        _fail(exc)


# -- schedules ----------------------------------------------------------
@schedule_app.command("status")
def schedule_status() -> None:
    try:
        rows = state.svc.schedules.list_all()
        if state.json:
            typer.echo(json.dumps(rows, indent=2, default=str))
            return
        _table(
            "Schedules",
            ["job", "kind", "backend", "sync", "installed", "next run", "missed"],
            [
                [
                    r["job_name"], r["schedule_kind"], r["backend"], r["sync_status"],
                    r["installed"], r["next_run_at"], r["missed_run"],
                ]
                for r in rows
            ],
        )
    except Exception as exc:
        _fail(exc)


@schedule_app.command("install")
def schedule_install(job_id: str, mode: str = typer.Option("user", "--mode")) -> None:
    try:
        _emit(state.svc.schedules.install(job_id, mode=mode, actor="cli"))
    except Exception as exc:
        _fail(exc)


@schedule_app.command("remove")
def schedule_remove(job_id: str, mode: str = typer.Option("user", "--mode")) -> None:
    try:
        _emit(state.svc.schedules.remove(job_id, mode=mode, actor="cli"))
    except Exception as exc:
        _fail(exc)


@schedule_app.command("render")
def schedule_render(job_id: str, mode: str = typer.Option("user", "--mode")) -> None:
    try:
        units = state.svc.schedules.preview_units(job_id, mode=mode)
        if state.json:
            typer.echo(json.dumps(units, indent=2))
        else:
            console.print(units["service_content"])
            console.print(units["timer_content"])
    except Exception as exc:
        _fail(exc)


# -- findings -----------------------------------------------------------
@findings_app.command("list")
def findings_list(active_only: bool = typer.Option(True, "--active/--all")) -> None:
    try:
        result = state.svc.health.evaluate(notify=False)
        rows = [f for f in result["findings"] if (not active_only or f["severity"] != "INFO")]
        if state.json:
            typer.echo(json.dumps(result, indent=2, default=str))
            return
        _table(
            "Health findings",
            ["rule", "severity", "title", "action"],
            [[f["rule_id"], f["severity"], f["title"], f["recommended_action"]] for f in rows],
        )
        console.print(f"Overall: [bold]{result['status']}[/bold]")
    except Exception as exc:
        _fail(exc)


@findings_app.command("ack")
def findings_ack(finding_id: str) -> None:
    try:
        from ironclad.db.models import HealthFinding, utcnow
        from ironclad.services import audit

        services = state.svc
        session = services.context.session_factory()
        try:
            finding = session.get(HealthFinding, finding_id)
            if finding is None:
                raise LookupError(f"finding {finding_id} not found")
            finding.status = "ACKNOWLEDGED"
            finding.acknowledged_at = utcnow()
            audit.record(
                session, actor="cli", action="finding.acknowledge",
                resource_type="health_finding", resource_id=finding.id,
            )
            session.commit()
        finally:
            session.close()
        _emit({"id": finding_id, "status": "ACKNOWLEDGED"})
    except Exception as exc:
        _fail(exc)


# -- reports ------------------------------------------------------------
@app.command()
def report(
    kind: str = typer.Option("status", "--kind", help="status|audit|recovery"),
    fmt: str = typer.Option("json", "--format", help="json|md|html"),
    ref: str | None = typer.Option(None, "--ref", help="Restore operation id for recovery reports."),
    output: Path | None = typer.Option(None, "--output"),
) -> None:
    try:
        report_data, content, path = state.svc.reports.generate(kind, fmt, ref, write=output is None)
        if output is not None:
            from ironclad.security.secrets import write_private_file

            write_private_file(output, content)
            path = output
        if state.json:
            payload = {"path": str(path) if path else None, "report": report_data}
            typer.echo(json.dumps(payload, indent=2, default=str))
        else:
            typer.echo(content if fmt != "json" else json.dumps(report_data, indent=2, default=str))
            if path:
                console.print(f"Written to {path}")
    except Exception as exc:
        _fail(exc)


GLOBAL_FLAGS = {"--json", "--quiet", "--no-color"}


def run() -> None:
    """Entry point that accepts global flags before or after the command."""
    import sys

    argv = sys.argv[1:]
    moved = [arg for arg in argv if arg in GLOBAL_FLAGS]
    rest = [arg for arg in argv if arg not in GLOBAL_FLAGS]
    sys.argv = [sys.argv[0], *moved, *rest]
    app()


if __name__ == "__main__":
    run()
