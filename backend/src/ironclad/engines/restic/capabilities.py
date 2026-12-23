"""restic version probing and the capability/security advisory matrix."""

from __future__ import annotations

import json
import re

from ironclad.engines.base import Capabilities, EngineError, ResticVersion
from ironclad.security.subprocess_runner import build_env, run

VERSION_JSON_ARGS = ("version", "--json")
_VERSION_TEXT = re.compile(r"restic\s+(\d+)\.(\d+)\.(\d+)")


def parse_version_output(output: str) -> ResticVersion:
    stripped = output.strip()
    if not stripped:
        raise EngineError("restic returned an empty version string", code="RESTIC_UNUSABLE")
    try:
        data = json.loads(stripped)
        raw = str(data.get("version", ""))
        match = _VERSION_TEXT.search(raw) or re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", raw)
    except (json.JSONDecodeError, AttributeError):
        match = _VERSION_TEXT.search(stripped)
    if not match:
        raise EngineError(f"cannot parse restic version from: {stripped[:200]}", code="RESTIC_UNUSABLE")
    major, minor, patch = (int(part) for part in match.groups()[:3])
    display = stripped.splitlines()[0] if stripped.splitlines() else stripped
    if display.startswith("{"):
        try:
            display = f"restic {json.loads(stripped).get('version', '')}"
        except json.JSONDecodeError:  # pragma: no cover
            display = f"restic {major}.{minor}.{patch}"
    return ResticVersion(raw=display.strip(), major=major, minor=minor, patch=patch)


def probe_version(restic_bin: str) -> ResticVersion:
    result = run([restic_bin, *VERSION_JSON_ARGS], env=build_env(), timeout=20)
    if result.returncode != 0 or not result.stdout_tail.strip():
        # Older builds lack --json; retry with the plain command.
        result = run([restic_bin, "version"], env=build_env(), timeout=20)
    if result.returncode != 0:
        raise EngineError(
            f"`{restic_bin} version` failed with exit {result.returncode}",
            code="RESTIC_UNUSABLE",
            hint="Install restic 0.20.0 or newer and set IRONCLAD_RESTIC_BIN.",
        )
    return parse_version_output(result.stdout_tail)


def capabilities_for(version: ResticVersion) -> Capabilities:
    advisories: list[str] = []
    if not version.at_least(0, 20):
        advisories.append(
            "restic is older than 0.20.0: upgrade for the restore write-escape fix, "
            "safe --ownership-by-name root fallback and native `prune --json` support."
        )
    if not version.at_least(0, 17):
        advisories.append(
            "restic is older than 0.17.0: exit code 10 is unavailable; "
            "missing repositories are detected from stderr text."
        )
    return Capabilities(
        version=version,
        has_exit_code_10=version.at_least(0, 17),
        has_prune_json=version.at_least(0, 20),
        advisories=tuple(advisories),
    )


def probe_capabilities(restic_bin: str) -> Capabilities:
    return capabilities_for(probe_version(restic_bin))
