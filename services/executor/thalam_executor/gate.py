"""Should the executor act on this proposal? (SPEC-007-R7, R10). Pure: facts in, a decision out.

It acts only on a proposal that is `ask`, approved, unexpired and not yet finished. Everything
else ends in an `outcome` row and never reaches an outside system. The facts come from the
database in one query (store.candidates), expiry already judged by the database's clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from thalam_executor.store import Candidate

RETRY_SECONDS = 60  # a failed step is tried again no sooner than this

Kind = Literal["act", "close", "wait"]


@dataclass(frozen=True)
class Verdict:
    kind: Kind
    outcome: str = ""  # for `close`: the outcome row to write


def judge(c: Candidate) -> Verdict:
    """`act` runs the steps, `close` records an outcome and calls nothing, `wait` does nothing."""
    if c.status == "refused":
        return Verdict("close", "refused")  # policy said never: it can never be approved
    if c.verdict == "deny":
        return Verdict("close", "denied")
    if c.expired:
        # Approved or not, too late. What was already done stays done, and is named honestly.
        if any(c.done(step) for step, _ in c.steps):
            return Verdict("close", "partial")
        if any(result == "failed" for _, result in c.steps):
            return Verdict("close", "failed")
        return Verdict("close", "expired")
    if c.verdict == "approve":
        if c.seconds_since_failure is not None and c.seconds_since_failure < RETRY_SECONDS:
            return Verdict("wait")
        return Verdict("act")
    return Verdict("wait")  # undecided and still inside its window
