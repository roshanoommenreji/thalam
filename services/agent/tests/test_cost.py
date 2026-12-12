# covers: SPEC-004-R3
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from thalam_agent.cost import BadBudget, cost_usd, parse_budget

ROOT = Path(__file__).resolve().parents[3]
NUMBERS = ROOT / "infra/modules/azure-guardrails/guardrails.json"
PRICES = json.loads(NUMBERS.read_text("utf-8"))["runaway"]


def test_cost_is_tokens_times_the_price_in_the_guardrails_file() -> None:
    expected = (Decimal(1000) * Decimal(str(PRICES["usd_per_million_input"]))
                + Decimal(200) * Decimal(str(PRICES["usd_per_million_output"]))) / 1_000_000
    assert cost_usd(1000, 200) == expected
    assert cost_usd(0, 0) == Decimal(0)


def test_no_agent_code_types_a_price() -> None:
    for number in (PRICES["usd_per_million_input"], PRICES["usd_per_million_output"]):
        spelled = {f"{number}", f"{number:.2f}"}
        for path in (ROOT / "services/agent/thalam_agent").glob("*.py"):
            text = path.read_text("utf-8")
            for word in spelled:
                typed = re.search(rf"(?<![\w.]){re.escape(word)}(?![\w.])", text)
                assert not typed, (path.name, word)


@pytest.mark.parametrize("raw", ["", "abc", "0", "-1", "10.01", "11", "nan", "<number>"])
def test_a_budget_that_is_not_a_number_in_range_is_refused(raw: str) -> None:
    with pytest.raises(BadBudget):
        parse_budget(raw)


@pytest.mark.parametrize("raw,value", [("10", "10"), ("0.5", "0.5"), ("9.99", "9.99")])
def test_a_budget_in_range_is_accepted(raw: str, value: str) -> None:
    assert parse_budget(raw) == Decimal(value)
