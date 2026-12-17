"""Which message is due for a proposal right now (SPEC-008-R7). Pure: age, what was sent, the clock.

Ages are minutes since the proposal was filed, read from the database's clock by the caller. Only
the latest due step is returned, so after downtime the approver sends one message, not a backlog.
"""

from __future__ import annotations

from thalam_shared.approval import Timings


def due(age_minutes: int, sent: frozenset[str], timings: Timings, *, decided: bool) -> str | None:
    """The one notice kind to send now, or None. Kinds: card, reminder, escalation, expired.

    A decided proposal gets nothing. The card always comes first, because every later message is a
    reply in its thread; and a proposal that expired with no card at all gets none, since nobody
    could have decided it."""
    if decided:
        return None
    if "card" not in sent:
        return "card" if age_minutes < timings.expire else None
    if age_minutes >= timings.expire:
        steps = ("expired",)
    elif age_minutes >= timings.escalate:
        steps = ("escalation",)
    elif age_minutes >= timings.reminder:
        steps = ("reminder",)
    else:
        return None
    return next((kind for kind in steps if kind not in sent), None)
