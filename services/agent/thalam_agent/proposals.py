"""Filing a proposal: the one thing the agent may write besides audit rows (SPEC-007-R2, R3).

The agent's database role can INSERT into `proposal` and read it back, and nothing else in the
chain: it cannot decide, execute or record an outcome. A proposal row is built entirely from a
validated ReleaseRecords, the policy's verdict, the OS user and the thread name. No model-written
word and no outside text reaches it (CLAUDE.md rule 4).
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import Connection, insert, select, text
from thalam_shared import models
from thalam_shared.db import engine
from thalam_shared.policy import Verdict
from thalam_shared.proposals import CloseRelease, GoNoGo, PublishNotes, ReleaseRecords


@dataclass(frozen=True)
class Filed:
    number: int
    existing: bool  # a proposal for this release was already on file inside the expiry window
    refused: bool = False


class ProposalSink(Protocol):
    def file(self, record: ReleaseRecords | GoNoGo | PublishNotes, verdict: Verdict,
             filed_by: str, thread: str) -> Filed: ...


def _agent_transaction() -> AbstractContextManager[Connection]:
    return engine("agent").begin()


class PostgresProposals:
    """The real sink. The check for an earlier proposal and the INSERT share one transaction and
    one advisory lock on the idempotency key, so two chats asking at once file one proposal."""

    def __init__(self, expiry_minutes: int,
                 transaction: Callable[[], AbstractContextManager[Connection]]
                 = _agent_transaction) -> None:
        self._minutes = expiry_minutes
        self._transaction = transaction

    def file(self, record: ReleaseRecords | GoNoGo | CloseRelease | PublishNotes,
             verdict: Verdict,
             filed_by: str, thread: str) -> Filed:
        key = record.idempotency_key
        with self._transaction() as connection:
            connection.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                               {"key": key})
            # The database's clock decides what is still open, as for the approver and executor.
            earlier = connection.execute(
                select(models.Proposal.id, models.Proposal.status)
                .where(models.Proposal.idempotency_key == key,
                       models.Proposal.at > text("now() - make_interval(mins => :minutes)")
                       .bindparams(minutes=self._minutes))
                .order_by(models.Proposal.id.desc()).limit(1)).first()
            if earlier is not None:
                return Filed(earlier.id, True, earlier.status == "refused")
            number = connection.execute(
                insert(models.Proposal).values(
                    kind=record.kind, component=record.component, version=record.version,
                    idempotency_key=key, filed_by=filed_by, thread=thread,
                    check_run_id=record.check_run_id,
                    watch_run_id=record.watch_run_id, notes_id=record.notes_id,
                    notes_hash=record.notes_hash,
                    policy_class=verdict.klass, reason=verdict.reason,
                    status="refused" if verdict.klass == "never" else "pending",
                ).returning(models.Proposal.id)).scalar_one()
        return Filed(number, False, verdict.klass == "never")
