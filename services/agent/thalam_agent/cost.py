"""What a hosted token costs, and the monthly budget (SPEC-004-R3, R6). The numbers live once, in
infra/modules/azure-guardrails/guardrails.json; nothing here repeats them."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

NUMBERS = Path(__file__).resolve().parents[3] / "infra/modules/azure-guardrails/guardrails.json"
MAX_BUDGET = Decimal(10)  # ADR-0013: the router's cap, below the model's own budget


class BadBudget(ValueError):
    """LLM_MONTHLY_TOKEN_BUDGET_USD is not a number from 0 (exclusive) to 10."""


def _prices() -> tuple[Decimal, Decimal]:
    data = json.loads(NUMBERS.read_text(encoding="utf-8"), parse_float=Decimal)
    return data["runaway"]["usd_per_million_input"], data["runaway"]["usd_per_million_output"]


def cost_usd(tokens_in: int, tokens_out: int) -> Decimal:
    price_in, price_out = _prices()
    return (Decimal(tokens_in) * price_in + Decimal(tokens_out) * price_out) / 1_000_000


def parse_budget(raw: str) -> Decimal:
    try:
        value = Decimal(raw.strip())
    except InvalidOperation:
        raise BadBudget("LLM_MONTHLY_TOKEN_BUDGET_USD must be a number") from None
    if not value.is_finite() or value <= 0 or value > MAX_BUDGET:
        raise BadBudget("LLM_MONTHLY_TOKEN_BUDGET_USD must be above 0 and at most 10")
    return value
