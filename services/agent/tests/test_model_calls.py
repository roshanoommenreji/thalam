# covers: SPEC-004-R2
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import pytest
from thalam_agent.calls import CallRow, Recorded
from thalam_agent.errors import AuditFailed
from thalam_agent.fakes import FakeModel
from thalam_agent.model import Model, ModelUnavailable


def recorded(model: Model, rows: list[CallRow], *, provider: str = "local",
             price: Callable[[int, int], Decimal] = lambda i, o: Decimal(0)) -> Recorded:
    return Recorded(model, purpose="pick", provider=provider, thread="t", write=rows.append,
                    price=price)


def test_one_call_writes_one_row_with_its_tokens_and_cost() -> None:
    rows: list[CallRow] = []
    model = recorded(FakeModel(["x" * 40]), rows, provider="hosted",
                     price=lambda i, o: Decimal(i + o) / 1000)
    assert model.complete("s" * 8, "u" * 8, {}) == "x" * 40
    (row,) = rows
    assert (row.purpose, row.provider, row.outcome, row.detail) == ("pick", "hosted", "ok", "")
    assert (row.tokens_in, row.tokens_out) == (4, 10)
    assert row.cost_usd == Decimal(14) / 1000 and row.latency_ms >= 0


def test_a_failed_call_is_recorded_and_still_raises() -> None:
    def boom(system: str, user: str) -> str:
        raise ModelUnavailable("ConnectError")

    rows: list[CallRow] = []
    with pytest.raises(ModelUnavailable):
        recorded(FakeModel(boom), rows).complete("s", "u", {})
    got = [(r.outcome, r.detail, r.cost_usd) for r in rows]
    assert got == [("failed", "ConnectError", Decimal(0))]


def test_a_skipped_call_is_a_row_with_no_tokens() -> None:
    rows: list[CallRow] = []
    recorded(FakeModel([]), rows, provider="hosted").skipped("cap")
    assert [(r.outcome, r.detail, r.tokens_in) for r in rows] == [("skipped", "cap", 0)]


def test_if_the_row_cannot_be_written_no_answer_is_returned() -> None:
    def refuse(row: CallRow) -> None:
        raise RuntimeError("db down")

    model = Recorded(FakeModel(["x"]), purpose="pick", provider="local", thread="t",
                     write=refuse, price=lambda i, o: Decimal(0))
    with pytest.raises(AuditFailed):
        model.complete("s", "u", {})
