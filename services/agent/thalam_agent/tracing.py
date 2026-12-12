"""Traces. A stub until Task 3 of SPEC-004 replaces it with the OpenTelemetry tracer."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

from thalam_agent.model import Usage


@contextmanager
def model_span(purpose: str, provider: str, model: str) -> Iterator[Any]:
    yield None


def finish_model_span(span: Any, usage: Usage, cost: Decimal, outcome: str) -> None:
    return None
