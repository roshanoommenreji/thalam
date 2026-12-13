# covers: SPEC-004-R9, SPEC-004-R10, SPEC-004-R11
from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from thalam_agent import tracing
from thalam_agent.calls import CallRow, Recorded
from thalam_agent.cost import cost_usd
from thalam_agent.fakes import FakeModel
from thalam_agent.fakes import ask_open as ask
from thalam_agent.flow import Deps, build
from thalam_agent.model import Model
from thalam_shared.graph import make_graph

EMPTY = make_graph([], [], [])
MARKER = "PLANTED-MARKER-7"
RELEASES = json.dumps({"lookup": "releases", "component": "", "version": ""})
SUMMARY = json.dumps({"summary": "nothing is in flight."})


@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracing.configure(provider)
    yield exporter
    tracing.configure(None)


def one_turn(question: str = "what is going out?", reply: str = RELEASES) -> None:
    model = FakeModel([reply, SUMMARY])
    rows: list[CallRow] = []

    def wrapped(purpose: str, inner: Model) -> Recorded:
        return Recorded(inner, purpose=purpose, provider="local", thread="t", write=rows.append,
                        price=cost_usd)

    deps = Deps(wrapped("phrase", model), lambda: EMPTY, lambda c, v: [], None,  # type: ignore[arg-type]
                date(2026, 12, 11), pick_model=wrapped("pick", model))
    ask(build(deps, InMemorySaver()), question, user="u", thread="t", model_name="fake",
        audit=lambda row: None, show=lambda text: None)


def test_a_turn_is_one_trace_with_a_span_for_each_step_and_each_model_call(
        spans: InMemorySpanExporter) -> None:
    one_turn()
    finished = spans.get_finished_spans()
    names = [s.name for s in finished]
    assert names.count("chat turn") == 1
    for step in ("pick", "run", "phrase"):
        assert step in names, names
    # One trace: the turn's context reached the LangGraph nodes.
    assert len({s.context.trace_id for s in finished}) == 1
    calls = [s for s in finished if s.name.startswith("chat ") and s.name != "chat turn"]
    assert len(calls) == 2
    for call in calls:
        attrs: Any = call.attributes
        assert attrs["gen_ai.operation.name"] == "chat"
        assert attrs["gen_ai.request.model"] == "fake"
        assert "gen_ai.usage.input_tokens" in attrs and "gen_ai.usage.output_tokens" in attrs
        assert json.loads(attrs["langfuse.observation.cost_details"])["total"] == 0


def text_of(span: ReadableSpan) -> list[str]:
    values = [str(v) for v in (span.attributes or {}).values()]
    return values + [str(e.attributes) for e in span.events]


def test_no_span_holds_the_question_a_planted_marker_or_a_summary_body(
        spans: InMemorySpanExporter) -> None:
    one_turn(question=f"what is going out? {MARKER}")
    for span in spans.get_finished_spans():
        for value in text_of(span):
            assert MARKER not in value
            assert "nothing is in flight" not in value
            assert "what is going out" not in value


class Hangs(SpanExporter):
    """An exporter whose network never answers, until the test lets it go."""

    release = threading.Event()

    def export(self, spans: Any) -> SpanExportResult:
        self.release.wait(30)
        return SpanExportResult.SUCCESS


def test_an_exporter_that_hangs_never_delays_the_flush_by_more_than_two_seconds() -> None:
    provider = TracerProvider()
    provider.add_span_processor(BatchSpanProcessor(Hangs(), schedule_delay_millis=10))
    tracing.configure(provider)
    try:
        one_turn()
        started = time.monotonic()
        tracing.flush(2.0)
        assert time.monotonic() - started < 3.0
    finally:
        Hangs.release.set()  # let the worker thread end, so the test run can exit
        tracing.configure(None)


@pytest.mark.parametrize("host,public,secret", [
    ("http://localhost:3000", "pk-lf-real", "sk-lf-real"),   # not https
    ("https://cloud.example", "pk-placeholder", "sk-lf-real"),
    ("https://cloud.example", "pk-lf-real", "sk-placeholder"),
    ("https://cloud.example", "", ""),
])
def test_export_is_off_unless_the_host_is_https_and_both_keys_look_real(
        host: str, public: str, secret: str) -> None:
    assert tracing.exporter_for(host, public, secret) is None


def test_export_is_on_for_an_https_host_and_real_keys() -> None:
    exporter = tracing.exporter_for("https://cloud.example", "pk-lf-1", "sk-lf-1")
    assert exporter is not None


def test_tracing_is_off_when_the_settings_are_missing() -> None:
    def read(name: str) -> str:
        raise KeyError(name)

    assert tracing.setup_from_env(read) is False
