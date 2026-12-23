"""Safe subprocess execution with bounded IO, timeouts and process groups."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ironclad.security.secrets import redactor

logger = logging.getLogger("ironclad.runner")

LineCallback = Callable[[str], None]

# Only these environment variables pass through to child processes.
ENV_ALLOWLIST = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "XDG_CACHE_HOME",
    "XDG_CONFIG_HOME",
    "XDG_RUNTIME_DIR",
    "USER",
    "LOGNAME",
)


class RunnerError(RuntimeError):
    """The subprocess could not be started safely."""


@dataclass
class RunResult:
    argv: list[str] = field(default_factory=list)
    returncode: int | None = None
    duration_seconds: float = 0.0
    timed_out: bool = False
    stdout_tail: str = ""
    stderr_tail: str = ""
    stdout_lines: list[str] = field(default_factory=list)
    stderr_lines: list[str] = field(default_factory=list)
    pid: int | None = None

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def safe_argv(self) -> list[str]:
        return [redactor.redact(part) for part in self.argv]


def _validate_argv(argv: Sequence[str]) -> list[str]:
    if not argv:
        raise RunnerError("empty argv")
    checked: list[str] = []
    for part in argv:
        if not isinstance(part, str):
            raise RunnerError("every argv element must be a string")
        if "\x00" in part:
            raise RunnerError("argv element contains a NUL byte")
        checked.append(part)
    return checked


def build_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {key: os.environ[key] for key in ENV_ALLOWLIST if key in os.environ}
    if "PATH" not in env:
        env["PATH"] = "/usr/local/bin:/usr/bin:/bin"
    if extra:
        for key, value in extra.items():
            if key.startswith("LD_") or key.startswith("DYLD_"):
                continue
            env[key] = value
    return env


def run(
    argv: Sequence[str],
    *,
    env: dict[str, str] | None = None,
    timeout: float = 120,
    cwd: str | os.PathLike[str] | None = None,
    on_stdout: LineCallback | None = None,
    on_stderr: LineCallback | None = None,
    on_start: Callable[[int], None] | None = None,
    tail_lines: int = 400,
) -> RunResult:
    """Run ``argv`` without a shell and stream output line by line."""
    checked = _validate_argv(argv)
    started = time.monotonic()
    result = RunResult(argv=checked)
    stdout_tail: deque[str] = deque(maxlen=tail_lines)
    stderr_tail: deque[str] = deque(maxlen=tail_lines)

    try:
        proc = subprocess.Popen(  # noqa: S603 - argv list, no shell
            checked,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env if env is not None else build_env(),
            cwd=cwd,
            start_new_session=True,
        )
    except (OSError, ValueError) as exc:
        raise RunnerError(f"failed to start {checked[0]}: {exc}") from exc

    result.pid = proc.pid
    if on_start is not None:
        try:
            on_start(proc.pid)
        except Exception:
            logger.debug("on_start callback failed", exc_info=True)

    def reader(
        stream: object,
        sink: deque[str],
        all_lines: list[str],
        callback: LineCallback | None,
    ) -> None:
        try:
            for raw in iter(stream.readline, ""):  # type: ignore[attr-defined]
                line = raw.rstrip("\n")
                safe = redactor.redact(line)
                sink.append(safe)
                all_lines.append(safe)
                if callback is not None:
                    try:
                        callback(line)
                    except Exception:
                        logger.debug("log callback failed", exc_info=True)
                if len(all_lines) > tail_lines * 8:
                    del all_lines[: tail_lines * 4]
        except (ValueError, OSError):
            logger.debug("reader stopped", exc_info=True)

    threads = [
        threading.Thread(
            target=reader,
            args=(proc.stdout, stdout_tail, result.stdout_lines, on_stdout),
            daemon=True,
        ),
        threading.Thread(
            target=reader,
            args=(proc.stderr, stderr_tail, result.stderr_lines, on_stderr),
            daemon=True,
        ),
    ]
    for thread in threads:
        thread.start()

    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        result.timed_out = True
        _terminate_group(proc)
    finally:
        for thread in threads:
            thread.join(timeout=5)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()
        result.returncode = proc.returncode
        result.duration_seconds = round(time.monotonic() - started, 3)
        result.stdout_tail = "\n".join(stdout_tail)
        result.stderr_tail = "\n".join(stderr_tail)
    return result


def _terminate_group(proc: subprocess.Popen[str], grace: float = 5.0) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=grace)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=grace)
    except subprocess.TimeoutExpired:  # pragma: no cover
        pass


def cancel_process_group(pid: int) -> None:
    """Send SIGTERM to a run's process group, then SIGKILL when needed."""
    try:
        os.killpg(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.killpg(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        return
