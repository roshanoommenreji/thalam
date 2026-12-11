# covers: SPEC-003-R14
"""The real model against the fixture company. Not in `testpaths`: run with `make evals`.

Skips without a model server; CI sets THALAM_REQUIRE_MODEL=1, which turns the skip into a failure.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
import yaml
from thalam_agent.model import ModelUnavailable, OllamaModel
from thalam_agent.pick import pick
from thalam_collector.company import read_company, to_graph

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
COMPANY = read_company(ROOT / "evals" / "company")
GRAPH = to_graph(COMPANY)
GOLDEN: list[dict[str, Any]] = yaml.safe_load((HERE / "golden.yaml").read_text(encoding="utf-8"))
ALLOWED_WRONG = 2  # at least 18 of 20


@pytest.fixture(scope="session")
def model() -> OllamaModel:
    found = OllamaModel(os.environ.get("LLM_LOCAL_MODEL", "granite4:3b"),
                        os.environ.get("LLM_LOCAL_BASE_URL", "http://127.0.0.1:11434"))
    try:
        found.complete("Reply with JSON.", "ping",
                       {"type": "object", "properties": {"ok": {"type": "boolean"}}})
    except ModelUnavailable as exc:
        if os.environ.get("THALAM_REQUIRE_MODEL") == "1":
            pytest.fail(f"no model: {exc}", pytrace=False)
        pytest.skip(f"no model: {exc}")
    return found


def test_golden_questions_meet_the_pass_mark(model: OllamaModel) -> None:
    assert len(GOLDEN) == 20
    wrong: list[str] = []
    for case in GOLDEN:
        got = pick(model, case["q"], [], sorted(GRAPH.components))
        expected = (case["lookup"], case.get("component", ""), str(case.get("version", "")))
        actual = (got.lookup.value, got.component, got.version)
        if actual != expected:
            wrong.append(f"{case['q']!r}: expected {expected}, got {actual}")
    print(f"\ngolden: {len(GOLDEN) - len(wrong)}/{len(GOLDEN)} on {model.name}")
    assert len(wrong) <= ALLOWED_WRONG, f"{len(wrong)} wrong:\n" + "\n".join(wrong)
