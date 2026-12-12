"""Every model call leaves one row (SPEC-004-R2) and one span (R9)."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from thalam_agent import tracing
from thalam_agent.errors import AuditFailed
from thalam_agent.model import Model, ModelUnavailable, Usage


@dataclass(frozen=True)
class CallRow:
    thread: str
    purpose: str
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    latency_ms: int
    outcome: str  # ok | failed | skipped
    detail: str   # a short reason from our own vocabulary, never outside text


class Recorded:
    """Wraps a model: same `complete`, plus the row and the span."""

    def __init__(self, inner: Model, *, purpose: str, provider: str, thread: str,
                 write: Callable[[CallRow], None],
                 price: Callable[[int, int], Decimal]) -> None:
        self.inner, self.purpose, self.provider, self.thread = inner, purpose, provider, thread
        self._write, self._price = write, price
        self.name = inner.name
        self.usage = Usage()

    def _record(self, usage: Usage, ms: int, outcome: str, detail: str) -> Decimal:
        cost = self._price(usage.tokens_in, usage.tokens_out) if self.provider == "hosted" \
            else Decimal(0)
        try:
            self._write(CallRow(self.thread, self.purpose, self.provider, self.inner.name,
                                usage.tokens_in, usage.tokens_out, cost, ms, outcome, detail))
        except Exception as exc:  # fail closed: the cap reads these rows
            raise AuditFailed(type(exc).__name__) from exc
        return cost

    def skipped(self, detail: str) -> None:
        self._record(Usage(), 0, "skipped", detail)

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        with tracing.model_span(self.purpose, self.provider, self.inner.name) as span:
            started = time.monotonic_ns()
            try:
                reply = self.inner.complete(system, user, schema)
            except ModelUnavailable as exc:
                ms = (time.monotonic_ns() - started) // 1_000_000
                # A reply that came back unusable was still billed, so the cap must see its tokens.
                usage = self.inner.usage
                cost = self._record(usage, ms, "failed", str(exc))
                tracing.finish_model_span(span, usage, cost, "failed")
                raise
            ms = (time.monotonic_ns() - started) // 1_000_000
            self.usage = self.inner.usage
            cost = self._record(self.usage, ms, "ok", "")
            tracing.finish_model_span(span, self.usage, cost, "ok")
            return reply
