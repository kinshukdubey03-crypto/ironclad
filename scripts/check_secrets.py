#!/usr/bin/env python3
"""Repository secret and artifact guard for IRONCLAD.

Scans tracked files (and an optional list supplied on stdin) for credential
patterns, runtime artifacts and accidental host paths. Exits non-zero when a
problem is found. Never prints the matched secret value.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# (name, regex) applied to file contents.
CONTENT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("GitHub classic token", re.compile(r"ghp_[A-Za-z0-9]{30,}")),
    ("GitHub fine-grained token", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Restic password assignment", re.compile(r"RESTIC_PASSWORD\s*=\s*['\"]?[^\s'\"]{4,}")),
    ("Generic bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._\-]{30,}")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
]

# File names that must never be tracked.
FORBIDDEN_NAMES = {
    ".env",
    "api_token",
    "hosts.yml",
}
FORBIDDEN_SUFFIXES = (
    ".db",
    ".db-wal",
    ".db-shm",
    ".sqlite",
    ".sqlite3",
    ".pem",
    ".key",
    ".log",
    ".jsonl",
)
FORBIDDEN_DIRS = {"node_modules", ".venv", ".tools", "dist", "__pycache__", ".demo"}

# Host path leakage (the development machine). Neutralised in docs.
HOST_PATH = re.compile(r"/home/[a-z][a-z0-9_-]{2,}/Projects")

# Files that legitimately contain example credential names.
ALLOWLIST = {
    "scripts/check_secrets.py",
    "docs/CONFIGURATION.md",
    "backend/tests/conftest.py",
}
ALLOWLIST_SUFFIXES = (".example",)
ALLOWLIST_PREFIXES = ("backend/tests/", "frontend/e2e/", "docs/openapi.json")


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        return [ROOT / p for p in out.split("\0") if p]
    except (subprocess.CalledProcessError, FileNotFoundError):
        return [p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]


def is_forbidden_path(rel: str) -> str | None:
    parts = Path(rel).parts
    if any(p in FORBIDDEN_DIRS for p in parts):
        return "forbidden directory"
    name = Path(rel).name
    if name in FORBIDDEN_NAMES or name.startswith("restic-pass"):
        return "forbidden filename"
    if name.endswith(FORBIDDEN_SUFFIXES) and not name.endswith(".example"):
        return "forbidden artifact"
    if name.endswith(".example"):
        return None
    return None


def allowed(rel: str) -> bool:
    if rel in ALLOWLIST:
        return True
    if rel.endswith(ALLOWLIST_SUFFIXES):
        return True
    return rel.startswith(ALLOWLIST_PREFIXES)


def scan(paths: list[Path]) -> list[str]:
    problems: list[str] = []
    for path in paths:
        try:
            rel = str(path.resolve().relative_to(ROOT))
        except ValueError:
            rel = str(path)
        reason = is_forbidden_path(rel)
        if reason:
            problems.append(f"{rel}: {reason}")
            continue
        if allowed(rel):
            continue
        try:
            if path.stat().st_size > 2_000_000:
                problems.append(f"{rel}: file too large to scan (>2MB)")
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for name, pattern in CONTENT_PATTERNS:
            m = pattern.search(text)
            if m:
                problems.append(f"{rel}: possible {name} at offset {m.start()}")
        if HOST_PATH.search(text) and not rel.startswith("docs/BUILD_STATE.md"):
            problems.append(f"{rel}: absolute development host path")
    return problems


def scan_history() -> list[str]:
    """Scan every added line in git history. Reports a commit, never the value."""
    problems: list[str] = []
    history = subprocess.run(
        ["git", "log", "--all", "-p", "--no-color", "--format=commit %H"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        errors="ignore",
    )
    if history.returncode != 0:
        return ["git history could not be read"]
    commit = "unknown"
    for line in history.stdout.splitlines():
        if line.startswith("commit "):
            commit = line.split(" ", 1)[1][:12]
            continue
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for name, pattern in CONTENT_PATTERNS:
            if pattern.search(line):
                problems.append(f"history {commit}: possible {name}")
                break
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged", action="store_true", help="scan only staged files")
    parser.add_argument("--history", action="store_true", help="also scan every commit")
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args(argv)

    if args.paths:
        targets = [Path(p) for p in args.paths]
    elif args.staged:
        out = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "-z"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        ).stdout
        targets = [ROOT / p for p in out.split("\0") if p]
    else:
        targets = tracked_files()

    problems = scan(targets)
    if args.history:
        problems.extend(scan_history())
    if problems:
        print("Secret/artifact scan FAILED:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 1
    print(f"Secret/artifact scan clean ({len(targets)} files).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
