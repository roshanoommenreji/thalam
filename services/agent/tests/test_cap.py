# covers: SPEC-004-R6
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from thalam_agent.router import Cap


def cap(spent: Callable[[], Decimal], limit: str = "10") -> Cap:
    return Cap(Decimal(limit), spent, price=lambda i, o: Decimal(i + o) / 1_000_000)


def test_it_allows_a_call_when_the_worst_case_stays_under_the_limit() -> None:
    assert cap(lambda: Decimal("9")).blocked("s" * 300, "u" * 300) is None


def test_it_blocks_when_the_month_is_at_or_over_the_limit() -> None:
    assert cap(lambda: Decimal("10")).blocked("s", "u") == "cap"
    assert cap(lambda: Decimal("11")).blocked("s", "u") == "cap"


def test_it_blocks_when_this_call_could_cross_the_limit() -> None:
    assert cap(lambda: Decimal("9.999999"), "10").blocked("s" * 3000, "u" * 3000) == "cap"


def test_it_blocks_when_the_spend_cannot_be_read() -> None:
    def broken() -> Decimal:
        raise RuntimeError("db down")

    assert cap(broken).blocked("s", "u") == "spend unreadable"
