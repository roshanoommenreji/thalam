"""One step, one outside system, safe to run twice (SPEC-007-R9, R10).

A Writer's `ensure()` looks first and creates only if the thing is missing, so a rerun after a
crash, a timeout or a half-finished proposal changes nothing that already exists. Failures raise
StepFailed with a word from a short vocabulary of ours: never a response body, an address, a token
or any text a person wrote (CLAUDE.md rule 4).
"""

from __future__ import annotations

from typing import Literal, Protocol

from thalam_shared.proposals import CloseRelease, PublishNotes, ReleaseRecords

Result = Literal["done", "already_done"]

# What a failed step may say. Anything else is a bug, and the store refuses to record it.
DETAILS = frozenset({"unreachable", "unauthorized", "rejected", "server_error", "bad_reply",
                     "not_configured"})


class StepFailed(Exception):
    """A step did not finish. `detail` is one of DETAILS; nothing else is carried."""

    def __init__(self, detail: str) -> None:
        if detail not in DETAILS:
            raise ValueError("a step failure is one of a fixed set of words")
        super().__init__(detail)
        self.detail = detail


class Writer(Protocol):
    def ensure(self, record: ReleaseRecords) -> tuple[Result, str]:
        """(done or already_done, a short validated reference such as a change number)."""
        ...


class Closer(Protocol):
    def ensure(self, record: CloseRelease) -> tuple[Result, str]:
        """The same contract as Writer, for the steps that close a release (SPEC-011-R10)."""
        ...


class Publisher(Protocol):
    def ensure(self, record: PublishNotes, description: str) -> tuple[Result, str]:
        """Write one description, safe to run twice (SPEC-023-R3)."""
        ...
