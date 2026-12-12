"""Traces (SPEC-004-R9 to R11): one per turn, metadata only, never in the way of an answer.

No question, Jira text, prompt or summary is ever put on a span: an exporter may send them off the
laptop. A span holds names the code chose (a step, a lookup), numbers and a verdict's first word.
"""

from __future__ import annotations

import base64
import json
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.trace import Span, Tracer

from thalam_agent.model import Usage

_provider: TracerProvider | None = None
_tracer: Tracer = trace.NoOpTracer()


def configure(provider: TracerProvider | None) -> None:
    """Use this provider; None switches tracing off."""
    global _provider, _tracer
    _provider = provider
    _tracer = provider.get_tracer("thalam_agent") if provider else trace.NoOpTracer()


@contextmanager
def span(name: str, **attributes: str | int | float | bool) -> Iterator[Span]:
    with _tracer.start_as_current_span(name, attributes=attributes) as current:
        yield current


@contextmanager
def model_span(purpose: str, provider: str, model: str) -> Iterator[Span]:
    with span(f"chat {purpose}", **{
            "gen_ai.operation.name": "chat", "gen_ai.provider.name": provider,
            "gen_ai.request.model": model, "langfuse.observation.type": "generation",
            "thalam.purpose": purpose}) as current:
        yield current


def finish_model_span(current: Span, usage: Usage, cost: Decimal, outcome: str) -> None:
    current.set_attribute("gen_ai.usage.input_tokens", usage.tokens_in)
    current.set_attribute("gen_ai.usage.output_tokens", usage.tokens_out)
    current.set_attribute("langfuse.observation.cost_details", json.dumps({"total": float(cost)}))
    current.set_attribute("thalam.outcome", outcome)


def exporter_for(host: str, public: str, secret: str) -> SpanExporter | None:
    """Langfuse over OTLP/HTTP, or None when it is not configured for real (R11)."""
    keys = (public, secret)
    if not host.startswith("https://") or any(not k or "placeholder" in k for k in keys):
        return None
    # Imported here: the exporter is the slow part of the import, and most runs have tracing off.
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    token = base64.b64encode(f"{public}:{secret}".encode()).decode()
    return OTLPSpanExporter(
        endpoint=f"{host.rstrip('/')}/api/public/otel/v1/traces",
        headers={"Authorization": f"Basic {token}", "x-langfuse-ingestion-version": "4"},
        timeout=2)


def setup_from_env(read: Callable[[str], str]) -> bool:
    """Turn tracing on from LANGFUSE_* if they are real. `read` is `setting`; missing is off."""
    try:
        exporter = exporter_for(read("LANGFUSE_HOST"), read("LANGFUSE_PUBLIC_KEY"),
                                read("LANGFUSE_SECRET_KEY"))
    except KeyError:  # MissingSetting is a KeyError (K3)
        return False
    if exporter is None:
        return False
    provider = TracerProvider(resource=Resource.create({"service.name": "thalam-agent"}))
    provider.add_span_processor(BatchSpanProcessor(exporter, export_timeout_millis=2000))
    configure(provider)
    return True


def flush(seconds: float = 2.0) -> None:
    """Send what is queued, for at most `seconds`. Never raises.

    The SDK's own `force_flush(timeout)` can wait on a stuck exporter for longer than it was told,
    so the wait is bounded here, on a thread that is let go of if it overruns.
    """
    if _provider is None:
        return

    def send(provider: TracerProvider = _provider) -> None:
        try:
            provider.force_flush(timedelta(seconds=seconds) // timedelta(milliseconds=1))
        except Exception:  # a trace is never worth an answer
            return

    worker = threading.Thread(target=send, daemon=True)
    worker.start()
    worker.join(seconds)
