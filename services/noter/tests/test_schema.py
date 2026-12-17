"""The model's reply is validated before anything else sees it (SPEC-010-R3)."""
# covers: SPEC-010-R3

from __future__ import annotations

import json

import pytest
from noter_cases import facts
from thalam_agent.fakes import FakeModel
from thalam_noter.draft import draft

SET = facts(("jira:FIN-411", "Fix rounding on refunds"), ("jira:FIN-412", "Retry failed captures"))


@pytest.mark.parametrize("reply", [
    "not json at all",
    "{}",
    json.dumps({"lines": "oops"}),
    json.dumps({"lines": [{"text": "x"}]}),  # no cites
    json.dumps({"lines": [{"text": 5, "cites": []}]}),
    json.dumps({"lines": [{"text": "x", "cites": "jira:FIN-411"}]}),
    json.dumps({"lines": [{"text": "x", "cites": [1]}]}),
])
def test_a_reply_that_is_not_the_schema_makes_a_template_only_draft(reply: str) -> None:
    got = draft(FakeModel([reply]), SET)
    assert got.drafted_by == "template"
    assert [line.fallback for line in got.lines] == [True, True]
    assert {c for line in got.lines for c in line.cites} == {"jira:FIN-411", "jira:FIN-412"}


def test_a_valid_reply_is_used() -> None:
    reply = json.dumps({"lines": [
        {"text": "Refund rounding is fixed.", "cites": ["jira:FIN-411"]},
        {"text": "Failed captures are retried.", "cites": ["jira:FIN-412"]}]})
    got = draft(FakeModel([reply]), SET)
    assert got.drafted_by == "model" and got.fallbacks == 0
    assert [line.text for line in got.lines] == ["Refund rounding is fixed.",
                                                 "Failed captures are retried."]
