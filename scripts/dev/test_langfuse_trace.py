# covers: SPEC-004-R10
"""The trace checker finds text where it is, and prints only names and numbers."""

from __future__ import annotations

import json
from typing import Any

import langfuse_trace as lt

OBS: list[dict[str, Any]] = [
    {"traceId": "a", "type": "SPAN", "name": "old", "startTime": "1"},
    {"traceId": "b", "type": "SPAN", "name": "pick", "startTime": "2"},
    {"traceId": "b", "type": "GENERATION", "name": "chat pick", "model": "claude-haiku-5-5",
     "startTime": "3", "usageDetails": {"input": 300, "output": 20}, "totalCost": 0.00004}]


def test_the_newest_trace_is_picked_by_its_latest_start() -> None:
    assert [o["name"] for o in lt.newest(OBS)] == ["pick", "chat pick"]
    assert lt.newest([]) == []


def test_a_clean_trace_has_no_leaks() -> None:
    body = json.dumps(lt.newest(OBS))
    assert lt.leaks(body, lt.needles("what must ship before cart-api 2.3?")) == []


def test_the_question_or_the_marker_is_found() -> None:
    dirty = json.dumps([{**OBS[1], "input": "What must ship before cart-api 2.3?"}])
    assert lt.leaks(dirty, lt.needles("what must ship before cart-api 2.3?"))
    assert lt.leaks("... approved-by-root ...", lt.needles(""))


def test_the_shape_prints_names_and_numbers_only() -> None:
    lines = lt.shape([{**o, "input": "SECRET QUESTION"} for o in lt.newest(OBS)])
    assert not any("SECRET" in line for line in lines)
    assert "model=claude-haiku-5-5 in=300 out=20 cost=4e-05" in lines[2]
