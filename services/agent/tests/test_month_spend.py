# covers: SPEC-004-R6
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session
from thalam_agent.store import month_spend_query

ROW = (
    "INSERT INTO model_call (at, thread, purpose, provider, model, tokens_in, tokens_out, "
    "cost_usd, latency_ms, outcome, detail) VALUES ({at}, 't', 'pick', '{provider}', 'm', 1, 1, "
    "{cost}, 1, '{outcome}', '')"
)


def test_month_spend_counts_only_this_months_hosted_rows(
    as_role: Callable[[str | None], Session],
) -> None:
    db = as_role(None)
    for at, provider, cost, outcome in [
        ("now()", "hosted", "0.25", "ok"),
        ("now()", "hosted", "0.50", "failed"),  # billed but unusable: still spend
        ("now() - interval '40 days'", "hosted", "9", "ok"),  # an earlier month
        ("now()", "local", "0", "ok"),
    ]:
        db.execute(text(ROW.format(at=at, provider=provider, cost=cost, outcome=outcome)))
    agent = as_role("thalam_agent")
    assert Decimal(agent.scalar(month_spend_query()) or 0) == Decimal("0.75")
