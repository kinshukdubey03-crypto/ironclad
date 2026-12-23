"""Version-aware mapping of restic exit codes to outcomes."""

from __future__ import annotations

from ironclad.engines.base import Capabilities, Outcome

REPOSITORY_MISSING_HINTS = (
    "is there a repository at",
    "unable to open config file",
    "repository does not exist",
    "no repository found",
    "config file does not exist",
)

CREDENTIAL_HINTS = (
    "wrong password",
    "invalid password",
    "ciphertext verification failed",
    "unable to open repository",
)

LOCKED_HINTS = ("repository is already locked", "unable to create lock", "lock exists")


def classify(
    code: int | None,
    *,
    operation: str,
    capabilities: Capabilities | None = None,
    stderr: str = "",
) -> Outcome:
    """Map an exit code, using text only where older restic lacks code 10."""
    if code is None:
        return Outcome.FAILED
    if code == 0:
        return Outcome.SUCCEEDED
    if code == 3:
        if operation in {"backup", "forget", "restore"}:
            return Outcome.PARTIAL_SUCCESS
        return Outcome.FAILED
    if code == 10:
        return Outcome.REPOSITORY_NOT_FOUND
    if code == 11:
        return Outcome.REPOSITORY_LOCKED
    if code == 12:
        return Outcome.INVALID_CREDENTIALS
    if code in {1, 2}:
        lowered = stderr.lower()
        if (
            capabilities is not None
            and not capabilities.has_exit_code_10
            and any(hint in lowered for hint in REPOSITORY_MISSING_HINTS)
        ):
            return Outcome.REPOSITORY_NOT_FOUND
        if any(hint in lowered for hint in CREDENTIAL_HINTS):
            return Outcome.INVALID_CREDENTIALS
        if any(hint in lowered for hint in LOCKED_HINTS):
            return Outcome.REPOSITORY_LOCKED
        return Outcome.FAILED
    return Outcome.FAILED


def human_hint(outcome: Outcome) -> str:
    return {
        Outcome.REPOSITORY_NOT_FOUND: "Run `ironclad repos init <id>` or check the repository location.",
        Outcome.REPOSITORY_LOCKED: "Inspect locks, then unlock only after confirming no run is active.",
        Outcome.INVALID_CREDENTIALS: "Check that the credential reference points to the correct password.",
        Outcome.PARTIAL_SUCCESS: (
            "Some files could not be read, so the snapshot is incomplete. "
            "Fix the unreadable paths and run the backup again."
        ),
        Outcome.TIMED_OUT: "The operation exceeded its timeout and its process group was stopped.",
    }.get(outcome, "")
