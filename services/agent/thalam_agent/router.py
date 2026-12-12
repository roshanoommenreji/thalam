"""Which model picks (SPEC-004-R4 to R6, R8).

The table is in code: the pick may go hosted, the phrase never.

A hosted failure is not a failure of the answer: the local model picks, one plain line says so, and
the row says why. After a failure hosted is left alone for a minute, so the pick's own retry does
not wait on the same error twice.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from thalam_agent.calls import Recorded
from thalam_agent.hosted import MAX_TOKENS, HostedUnavailable
from thalam_agent.model import Usage

COOL_DOWN = 60.0
CHARS_PER_TOKEN = 3  # pessimistic for English, so the worst-case estimate errs high


class Cap:
    """The month's hosted spend against the limit, read before each call (R6).

    It adds the worst this call could cost to the month so far, so one call cannot be the one that
    crosses the line. The month is summed from `model_call`, which a failed or unusable reply also
    writes to, so billed-but-useless calls count too.
    """

    def __init__(
        self,
        limit: Decimal,
        spent: Callable[[], Decimal],
        price: Callable[[int, int], Decimal],
    ) -> None:
        self._limit, self._spent, self._price = limit, spent, price

    def blocked(self, system: str, user: str) -> str | None:
        try:
            month = self._spent()
        except Exception:  # unreadable spend is treated as no room, never as free
            return "spend unreadable"
        worst = self._price((len(system) + len(user)) // CHARS_PER_TOKEN + 1, MAX_TOKENS)
        return "cap" if month + worst >= self._limit else None


class PickRouter:
    """Quacks like a `Model`, so `Deps.pick_model` can hold it."""

    def __init__(
        self,
        local: Recorded,
        hosted: Recorded | None,
        cap: Cap | None,
        notice: Callable[[str], None],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._local, self._hosted, self._cap, self._notice, self._clock = (
            local,
            hosted,
            cap,
            notice,
            clock,
        )
        self._quiet_until = 0.0
        self.name = local.name
        self.usage = Usage()

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        reason = self._why_not_hosted(system, user)
        if reason is None:
            assert self._hosted is not None
            try:
                reply = self._hosted.complete(system, user, schema)
            except HostedUnavailable as exc:
                self._quiet_until = self._clock() + COOL_DOWN
                self._notice(f"(hosted model unavailable: {exc}; the local model picked)")
            else:
                self.name, self.usage = self._hosted.name, self._hosted.usage
                return reply
        elif self._hosted is not None and reason != "cooling down":
            self._hosted.skipped(reason)
            self._notice(f"(hosted model not used: {reason}; the local model picked)")
        reply = self._local.complete(system, user, schema)
        self.name, self.usage = self._local.name, self._local.usage
        return reply

    def _why_not_hosted(self, system: str, user: str) -> str | None:
        if self._hosted is None:
            return "off"
        if self._clock() < self._quiet_until:
            return "cooling down"
        return self._cap.blocked(system, user) if self._cap else None
