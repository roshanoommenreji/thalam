# SPEC-004: A hosted pick, a cost cap in code and traces — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `make chat` shows its facts within 20 seconds because the pick step runs on Claude Haiku 5.5 on Foundry, every model call is recorded and traced, and the month's hosted spend is capped in code. Everything still works, slower, when the hosted model is parked or off.

**Architecture:** The model protocol gains a `usage` attribute. A `Recorded` wrapper writes one `model_call` row and one OpenTelemetry span per call. A `PickRouter` tries the hosted model first (only when `LLM_HOSTED_ROUTES=pick`, the cap allows it and its cool-down is over) and otherwise uses the local one, printing one plain line when it falls back. The phrase step is never routed to hosted.

**Tech Stack:** Python 3.11, `anthropic` (its `AnthropicFoundry` client), `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`, SQLAlchemy 2, Alembic, Pydantic 2, pytest.

**Spec:** [SPEC-004](../SPEC-004-phase-2-hosted-pick-and-tracing.md).

## As built (2026-12-13)

The code blocks below are the plan as approved on 2026-12-12 and are kept as written. Where `main`
differs, the code wins. The places:

- **Tasks 5 to 7 (#65) went as one PR,** and Task 8 as the last, because Roshan asked for fewer
  push-and-merge cycles after Task 4.
- **`HostedUnavailable` is a `ModelUnavailable`** (Task 5), so that `Recorded` writes a `failed` row
  with the tokens and cost of a reply that was billed but unusable. The router still catches it by
  name.
- **The Langfuse read in Task 8 step 3 uses `/api/public/v2/observations`,** grouped by trace. The
  `/api/public/traces` endpoint the plan named was removed from Langfuse Cloud on 2026-11-16
  (`scripts/dev/langfuse_trace.py`).
- **The hosted eval switch waits out a 429** (`Waiting` in `evals/chat/test_chat_evals.py`) instead
  of falling back, and the 14 unseen questions are a new set, `evals/chat/unseen.yaml`.
- **A hosted pick is about 1,040 tokens in, not 330** (the plan's estimate): see the spec's Measured
  and ADR-0017.
- **The proof ran in one process** for its timing, because on that day `import anthropic` took
  about 60 seconds.

## How every task ends

- One branch per task, `feat/THL-3-<slug>`, one PR, squash merge after CI is green and on Roshan's go.
- `make lint` **after the last edit and before the commit** (PR #55 failed `lint` for skipping this), and `make test`. Local database tests need `make db-up`, `make migrate` and `make db-roles`.
- Every test file starts with its `# covers:` line. Commit subjects start with `feat`, `fix`, `docs`, `infra` or `chore`, carry `THL-3`, and are at most 100 characters.
- No task writes a real address, key or account name into any file (rule 6).

## Verified before this plan was written (2026-12-12)

- **`AnthropicFoundry`** exists in the `anthropic` package. `AnthropicFoundry(api_key=..., resource=..., http_client=..., max_retries=0, timeout=...)` posts to `https://<resource>.services.ai.azure.com/anthropic/v1/messages`, sends the key as `x-api-key`, and returns `usage.input_tokens` and `usage.output_tokens`. With `tools=[...]` and `tool_choice={"type": "tool", "name": ...}` the reply holds a `tool_use` block whose `.input` is a dict. A fake transport works: `httpx2.MockTransport` inside `anthropic.DefaultHttpxClient(transport=..., follow_redirects=False)`. The SDK is built on **`httpx2`**, so a client passed to it must come from `httpx2`, not `httpx`. Run in a throwaway environment, no network.
- **Langfuse** reads OTLP at `<host>/api/public/otel/v1/traces` with `Authorization: Basic base64(public:secret)` and `x-langfuse-ingestion-version: 4`. It maps `gen_ai.request.model`, `gen_ai.usage.input_tokens` and `gen_ai.usage.output_tokens` to a generation's model and usage, `langfuse.observation.cost_details` (a JSON string) to its cost, `langfuse.session.id` to a session, and `langfuse.observation.type` to the observation kind. Hobby is free: 50,000 units a month, 30 days of data.
- **To check while building (not before):** that LangGraph runs a node inside the caller's OpenTelemetry context, so a span opened in `ask` is the parent of one opened in a node (Task 3 tests it first, and names the fallback); and the price per million tokens (re-read from Azure on the day of Task 8).

## File map

| Path | Holds |
|---|---|
| `migrations/versions/0003_model_call.py` | the `model_call` table |
| `services/shared/thalam_shared/models.py` | `ModelCall` (modify) |
| `scripts/ops/db-roles.sql` | `thalam_agent`: `INSERT` and `SELECT` on `model_call`; the loader gets no sequence (modify) |
| `services/agent/thalam_agent/errors.py` | `AuditFailed`, moved here so the recorder can raise it (create) |
| `services/agent/thalam_agent/model.py` | `Usage`, `Model.usage`, Ollama token counts (modify) |
| `services/agent/thalam_agent/cost.py` | prices from `guardrails.json`, `cost_usd`, `Budget` parsing (create) |
| `services/agent/thalam_agent/calls.py` | `CallRow`, `Recorded` (create) |
| `services/agent/thalam_agent/tracing.py` | the tracer, `configure`, `setup_from_env`, `flush` (create) |
| `services/agent/thalam_agent/hosted.py` | `HostedModel`, `HostedUnavailable`, `make_hosted` (create) |
| `services/agent/thalam_agent/router.py` | `Cap`, `PickRouter` (create) |
| `services/agent/thalam_agent/flow.py` | `Deps.pick_model`, spans in the three nodes (modify) |
| `services/agent/thalam_agent/chat.py` | the root span; `AuditFailed` re-exported (modify) |
| `services/agent/thalam_agent/store.py` | `write_call`, `month_spend` (modify) |
| `services/agent/thalam_agent/__main__.py` | builds the models, router, tracing; flushes at exit (modify) |
| `services/agent/thalam_agent/fakes.py` | `FakeModel.usage` (modify) |
| `.env.example`, `pyproject.toml`, `uv.lock` | new names and dependencies (modify) |
| `blueprint/changes/ACR-005-model-calls.md` | the change record (create) |

## Task 1: `model_call`, its grants and ACR-005 (R1)

**Files:** create `migrations/versions/0003_model_call.py`, `blueprint/changes/ACR-005-model-calls.md`; modify `services/shared/thalam_shared/models.py`, `scripts/ops/db-roles.sql`, `services/shared/tests/test_migrations.py`, `test_exact_grants.py`, `test_db_roles.py`, and the spec (R1 gains one column).

- [ ] **Step 1: Amend the spec first (one column)**

In `docs/specs/SPEC-004-phase-2-hosted-pick-and-tracing.md`, R1's column list gains `detail` after `outcome`, and `outcome` is spelled out: `outcome` (`ok`, `failed` or `skipped`) and `detail` (a short reason, no free text from outside). R5's last sentence becomes "...and the row records the reason in `detail`". Why: a reason ("parked", "cap") is not an outcome, and one column holding both cannot carry a check constraint.

- [ ] **Step 2: Write the failing tests**

In `services/shared/tests/test_migrations.py` change `TABLES` to include `"model_call"` and rename the test to `test_the_nine_tables_and_nothing_else`.

In `services/shared/tests/test_exact_grants.py`:

```python
# in test_the_agent_holds_exactly_its_grants
    assert _table_grants(db, AGENT) == {**{t: {"SELECT"} for t in SEVEN},
                                        "audit_event": {"INSERT"},
                                        "model_call": {"SELECT", "INSERT"}}
```

and in `test_the_loader_may_use_its_sequences_and_nobody_else_may_use_any`: add `assert "model_call_id_seq" in sequences` and change `loader_uses = sequence not in ("audit_event_id_seq", "model_call_id_seq")`.

In `services/shared/tests/test_db_roles.py` add `"model_call": "model"` to `COLUMN` (its test needs one text column to probe) and add, with `# covers: SPEC-004-R1` at the top of the file's covers line:

```python
def _call_row(provider: str = "hosted") -> str:
    return ("INSERT INTO model_call (thread, purpose, provider, model, tokens_in, tokens_out,"
            f" cost_usd, latency_ms, outcome, detail) VALUES ('t', 'pick', '{provider}', 'm',"
            " 10, 2, 0.00001, 50, 'ok', '')")


def test_the_agent_appends_and_reads_model_calls_and_changes_none(as_role: Switch) -> None:
    db = as_role(None)
    assert _may(db, as_role, "thalam_agent", _call_row())
    assert _may(db, as_role, "thalam_agent", "SELECT coalesce(sum(cost_usd), 0) FROM model_call")
    for sql in ("UPDATE model_call SET cost_usd = 0", "DELETE FROM model_call",
                "TRUNCATE model_call"):
        assert not _may(db, as_role, "thalam_agent", sql), sql


def test_nobody_else_touches_model_calls(as_role: Switch) -> None:
    db = as_role(None)
    for role in ("thalam_loader", "thalam_reader"):
        for sql in (_call_row(), "DELETE FROM model_call"):
            assert not _may(db, as_role, role, sql), (role, sql)
    assert _may(db, as_role, "thalam_reader", "SELECT count(*) FROM model_call")  # the reader reads all
```

- [ ] **Step 3: Run them and see them fail**

`uv run pytest services/shared/tests -q -x` fails: no `model_call` table.

- [ ] **Step 4: Write the model, the migration and the grants**

`models.py`, after `AuditEvent` (add `Numeric` to the SQLAlchemy imports):

```python
class ModelCall(Base):
    """One row per model call, local or hosted (SPEC-004-R1). No free text: the cap reads it."""

    __tablename__ = "model_call"
    __table_args__ = (
        CheckConstraint("purpose IN ('pick', 'phrase')", name="purpose"),
        CheckConstraint("provider IN ('local', 'hosted')", name="provider"),
        CheckConstraint("outcome IN ('ok', 'failed', 'skipped')", name="outcome"),
    )
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    thread: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    tokens_in: Mapped[int] = mapped_column()
    tokens_out: Mapped[int] = mapped_column()
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(14, 8))
    latency_ms: Mapped[int] = mapped_column()
    outcome: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text)
```

(`from decimal import Decimal` at the top.) Migration `0003_model_call.py`, `revision = "0003"`, `down_revision = "0002"`, creating the same columns with `op.f(...)` constraint names `pk_model_call` and `ck_model_call_purpose|provider|outcome`, and a downgrade that does `op.drop_table("model_call")`.

`db-roles.sql`, in the agent block, after the `audit_event` line:

```sql
-- SPEC-004-R1: the agent appends model calls and reads them back, because the monthly cap is a
-- sum over them. The rows hold numbers and names only. Its INSERT needs no sequence grant.
GRANT INSERT, SELECT ON model_call TO thalam_agent;
```

and next to the loader's `REVOKE ... audit_event_id_seq`:

```sql
REVOKE ALL ON SEQUENCE model_call_id_seq FROM thalam_loader;
```

- [ ] **Step 5: ACR-005**

`blueprint/changes/ACR-005-model-calls.md`, same shape as ACR-004: Kind minor, one security-relevant part (K2); Version ARCH-2.1 to ARCH-2.2; Affects K1 (a ninth table), K2 (`thalam_agent`: `INSERT` and `SELECT` on `model_call`), K3 (names, Task 6), `BASELINE.lock`; Why: the cap needs the month's spend; Alternatives: a counter file (lost on a second machine, not audited) or giving the agent `SELECT` on `audit_event` (that table holds questions); Rollback: `alembic downgrade 0002`, re-run `make db-roles`. Status: proposed.

- [ ] **Step 6: Run, lint, commit**

`make migrate && make db-roles && uv run pytest services/shared -q` passes; `make lint`; then

```bash
git add migrations services/shared scripts/ops blueprint/changes docs/specs
git commit -m "feat: THL-3 model_call table and the agent's grants on it (ACR-005, SPEC-004-R1)"
```

## Task 2: Usage, prices and the recorder (R2, R3)

**Files:** create `errors.py`, `cost.py`, `calls.py`, `tests/test_cost.py`, `tests/test_model_calls.py`; modify `model.py`, `fakes.py`, `chat.py`, `store.py`, `scripts/dev/test_budget_wiring.py`.

- [ ] **Step 1: Write the failing tests**

`services/agent/tests/test_cost.py`:

```python
# covers: SPEC-004-R3
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest
from thalam_agent.cost import BadBudget, cost_usd, parse_budget

ROOT = Path(__file__).resolve().parents[3]
PRICES = json.loads((ROOT / "infra/modules/azure-guardrails/guardrails.json").read_text("utf-8"))["runaway"]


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
                assert not re.search(rf"(?<![\w.]){re.escape(word)}(?![\w.])", text), (path.name, word)


@pytest.mark.parametrize("raw", ["", "abc", "0", "-1", "10.01", "11", "nan", "<number>"])
def test_a_budget_that_is_not_a_number_in_range_is_refused(raw: str) -> None:
    with pytest.raises(BadBudget):
        parse_budget(raw)


@pytest.mark.parametrize("raw,value", [("10", "10"), ("0.5", "0.5"), ("9.99", "9.99")])
def test_a_budget_in_range_is_accepted(raw: str, value: str) -> None:
    assert parse_budget(raw) == Decimal(value)
```

`services/agent/tests/test_model_calls.py`:

```python
# covers: SPEC-004-R2
from __future__ import annotations

from decimal import Decimal

import pytest
from thalam_agent.calls import CallRow, Recorded
from thalam_agent.errors import AuditFailed
from thalam_agent.fakes import FakeModel
from thalam_agent.model import ModelUnavailable


def recorded(model, rows, *, provider="local", price=lambda i, o: Decimal(0)):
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
    assert [(r.outcome, r.detail, r.cost_usd) for r in rows] == [("failed", "ConnectError", 0)]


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
```

Add to `scripts/dev/test_budget_wiring.py`'s `CODE` list the agent's source files (`*(ROOT / "services" / "agent" / "thalam_agent").glob("*.py")`) so the existing "no code types a number again" test covers them too.

- [ ] **Step 2: Run them and see them fail** (`ModuleNotFoundError: thalam_agent.cost`).

- [ ] **Step 3: Implement**

`errors.py`:

```python
"""Errors shared by modules that must not import each other."""

from __future__ import annotations


class AuditFailed(Exception):
    """A step could not be recorded, so it is not shown."""
```

`chat.py`: delete its own `class AuditFailed` and add `from thalam_agent.errors import AuditFailed  # noqa: F401  (re-exported: callers import it from here)`.

`model.py`: add

```python
@dataclass(frozen=True)
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0
```

`Model` protocol gains `usage: Usage` with the docstring "tokens of the most recent `complete`; this program asks one question at a time". In `OllamaModel.__init__` set `self.usage = Usage()`; after `invoke`, `meta = message.usage_metadata or {}` and `self.usage = Usage(meta.get("input_tokens", 0), meta.get("output_tokens", 0))`.

`fakes.py`: `FakeModel.__init__` sets `self.usage = Usage()`; in `complete`, after choosing the reply, `self.usage = Usage(len(system + user) // 4, len(reply) // 4)` (compute the reply into a variable first).

`cost.py`:

```python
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
```

`calls.py`:

```python
"""Every model call leaves one row (SPEC-004-R2) and one span (R9)."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from thalam_agent import tracing
from thalam_agent.errors import AuditFailed
from thalam_agent.model import Model, ModelUnavailable, Usage


@dataclass(frozen=True)
class CallRow:
    thread: str
    purpose: str
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    latency_ms: int
    outcome: str  # ok | failed | skipped
    detail: str   # a short reason from our own vocabulary, never outside text


class Recorded:
    """Wraps a model: same `complete`, plus the row and the span."""

    def __init__(self, inner: Model, *, purpose: str, provider: str, thread: str,
                 write: Callable[[CallRow], None],
                 price: Callable[[int, int], Decimal]) -> None:
        self.inner, self.purpose, self.provider, self.thread = inner, purpose, provider, thread
        self._write, self._price = write, price
        self.name = inner.name
        self.usage = Usage()

    def _record(self, usage: Usage, ms: int, outcome: str, detail: str) -> Decimal:
        cost = self._price(usage.tokens_in, usage.tokens_out) if self.provider == "hosted" \
            else Decimal(0)
        try:
            self._write(CallRow(self.thread, self.purpose, self.provider, self.inner.name,
                                usage.tokens_in, usage.tokens_out, cost, ms, outcome, detail))
        except Exception as exc:  # fail closed: the cap reads these rows
            raise AuditFailed(type(exc).__name__) from exc
        return cost

    def skipped(self, detail: str) -> None:
        self._record(Usage(), 0, "skipped", detail)

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        with tracing.model_span(self.purpose, self.provider, self.inner.name) as span:
            started = time.monotonic()
            try:
                reply = self.inner.complete(system, user, schema)
            except ModelUnavailable as exc:
                ms = int((time.monotonic() - started) * 1000)
                self._record(Usage(), ms, "failed", str(exc))
                tracing.finish_model_span(span, Usage(), Decimal(0), "failed")
                raise
            ms = int((time.monotonic() - started) * 1000)
            self.usage = self.inner.usage
            cost = self._record(self.usage, ms, "ok", "")
            tracing.finish_model_span(span, self.usage, cost, "ok")
            return reply
```

(`tracing.model_span` and `finish_model_span` exist after Task 3; until then Task 2 adds a stub `tracing.py` containing a context manager that yields `None` and a no-op `finish_model_span`, which Task 3 replaces. This keeps every task's tests green on its own.)

`store.py`: add

```python
def write_call(row: CallRow) -> None:
    with engine("agent").begin() as connection:
        connection.execute(insert(models.ModelCall).values(**asdict(row)).inline())
```

with `from thalam_agent.calls import CallRow` guarded to avoid a cycle (`calls` does not import `store`, so the import is safe).

- [ ] **Step 4: Run, lint, commit**

`uv run pytest services/agent scripts/dev -q`, then `make lint`, then

```bash
git add services scripts/dev
git commit -m "feat: THL-3 usage, prices from the guardrails file and the call recorder (SPEC-004-R2, R3)"
```

## Task 3: Traces that carry no free text (R9, R10, R11)

**Files:** replace the stub `tracing.py`; modify `flow.py`, `chat.py`, `pyproject.toml`, `uv.lock`; create `tests/test_tracing.py`.

- [ ] **Step 1: Add the dependencies**

`uv add opentelemetry-sdk opentelemetry-exporter-otlp-proto-http` (and nothing else), then `uv sync --locked --all-extras`.

- [ ] **Step 2: Write the failing tests**

`services/agent/tests/test_tracing.py`:

```python
# covers: SPEC-004-R9, SPEC-004-R10, SPEC-004-R11
from __future__ import annotations

import json
import time
from datetime import date

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from thalam_agent import tracing
from thalam_agent.calls import Recorded
from thalam_agent.chat import ask
from thalam_agent.cost import cost_usd
from thalam_agent.fakes import FakeModel
from thalam_agent.flow import Deps, build
from thalam_shared.graph import make_graph

EMPTY = make_graph([], [], [])
MARKER = "PLANTED-MARKER-7"
RELEASES = json.dumps({"lookup": "releases", "component": "", "version": ""})
SUMMARY = json.dumps({"summary": "nothing is in flight."})


@pytest.fixture
def spans():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracing.configure(provider)
    yield exporter
    tracing.configure(None)


def one_turn(question: str = "what is going out?", reply: str = RELEASES):
    model = FakeModel([reply, SUMMARY])
    rows = []
    wrapped = lambda purpose, m: Recorded(m, purpose=purpose, provider="local", thread="t",  # noqa: E731
                                          write=rows.append, price=cost_usd)
    deps = Deps(wrapped("phrase", model), lambda: EMPTY, lambda c, v: [], None,  # type: ignore[arg-type]
                date(2026, 12, 11), pick_model=wrapped("pick", model))
    ask(build(deps, InMemorySaver()), question, user="u", thread="t", model_name="fake",
        audit=lambda row: None, show=lambda text: None)


def test_a_turn_is_one_trace_with_a_span_for_each_step_and_each_model_call(spans) -> None:
    one_turn()
    finished = spans.get_finished_spans()
    names = [s.name for s in finished]
    assert names.count("chat turn") == 1
    for step in ("pick", "run", "phrase"):
        assert step in names, names
    assert len({s.context.trace_id for s in finished}) == 1  # one trace: context reached the nodes
    calls = [s for s in finished if s.name.startswith("chat ") and s.name != "chat turn"]
    assert len(calls) == 2
    for call in calls:
        attrs = call.attributes
        assert attrs["gen_ai.operation.name"] == "chat"
        assert attrs["gen_ai.request.model"] == "fake"
        assert "gen_ai.usage.input_tokens" in attrs and "gen_ai.usage.output_tokens" in attrs
        assert json.loads(attrs["langfuse.observation.cost_details"])["total"] == 0


def test_no_span_holds_the_question_a_planted_marker_or_a_summary_body(spans) -> None:
    one_turn(question=f"what is going out? {MARKER}")
    for span in spans.get_finished_spans():
        for value in span.attributes.values():
            assert MARKER not in str(value)
            assert "nothing is in flight" not in str(value)
            assert "what is going out" not in str(value)
        for event in span.events:
            assert MARKER not in str(event.attributes)


class Hangs(SpanExporter):
    def export(self, spans):  # type: ignore[no-untyped-def]
        time.sleep(30)
        return SpanExportResult.SUCCESS


def test_an_exporter_that_hangs_never_delays_the_flush_by_more_than_two_seconds() -> None:
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    provider = TracerProvider()
    provider.add_span_processor(BatchSpanProcessor(Hangs(), schedule_delay_millis=10))
    tracing.configure(provider)
    try:
        one_turn()
        started = time.monotonic()
        tracing.flush(2.0)
        assert time.monotonic() - started < 3.0
    finally:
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
```

- [ ] **Step 3: Run them and see them fail** (`tracing.configure` is missing).

- [ ] **Step 4: Implement**

`tracing.py` (replaces the stub):

```python
"""Traces (SPEC-004-R9 to R11): one per turn, metadata only, never in the way of an answer.

No question, Jira text, prompt or summary is ever put on a span: an exporter may send them off the
laptop. A span holds names the code chose (a step, a lookup), numbers and a verdict's first word.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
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
    token = base64.b64encode(f"{public}:{secret}".encode()).decode()
    return OTLPSpanExporter(
        endpoint=f"{host.rstrip('/')}/api/public/otel/v1/traces",
        headers={"Authorization": f"Basic {token}", "x-langfuse-ingestion-version": "4"},
        timeout=2)


def setup_from_env(read: Any) -> bool:
    """Turn tracing on from LANGFUSE_* if they are real. `read` is `setting`; a missing name is off."""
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
    """Send what is queued, for at most `seconds`. Never raises."""
    if _provider is None:
        return
    try:
        _provider.force_flush(int(seconds * 1000))
    except Exception:  # a trace is never worth an answer
        return
```

`flow.py`: in each of the three node functions wrap the body in `with tracing.span("pick")`, `"run"`, `"phrase"`; in `run_step`, after computing facts, `current.set_attribute("thalam.lookup", wanted["lookup"])` and `thalam.lines` = `len(facts.lines)`. `chat.py`: wrap the `app.stream` loop in `with tracing.span("chat turn", **{"langfuse.trace.name": "chat turn", "langfuse.session.id": thread}) as root:` and at the end set `root.set_attribute("thalam.outcome", facts.outcome)` and `thalam.verdict` to `verdict.split(":")[0]`. Add the `Deps.pick_model` field (Task 5 uses it) now so the test above compiles: `pick_model: Model | None = None` as the **last** field, and `pick_step` calls `(deps.pick_model or deps.model)`.

- [ ] **Step 5: If the nodes do not share the turn's trace**

If `test_a_turn_is_one_trace...` fails only on `len({trace_id}) == 1`, LangGraph is running nodes outside the caller's context. Then do not guess: open the node spans in `ask` instead, around the `stream` events (`"choose"`, `"look"`, `"word"` updates arrive in order), and record each step's span from the time the previous update arrived. Change this plan's file map and the test names to match, and say so in the journal.

- [ ] **Step 6: Run, lint, commit**

`uv run pytest services/agent -q`; `make lint`; `uv run python -c "import thalam_agent.tracing"` takes under a second extra (print `-X importtime` if in doubt: tracing must not be imported by the chat's start-up path more than once);

```bash
git add services pyproject.toml uv.lock
git commit -m "feat: THL-3 one trace per turn with no free text, off unless Langfuse is set (SPEC-004-R9 to R11)"
```

## Task 4: The Foundry client (R7)

**Files:** create `hosted.py`, `tests/test_hosted.py`; modify `pyproject.toml`, `uv.lock`.

- [ ] **Step 1: Add the dependency** — `uv add anthropic`; `uv sync --locked --all-extras`. (The package is imported only when hosted is switched on, so a run without it pays nothing at start-up.)

- [ ] **Step 2: Write the failing tests** (`services/agent/tests/test_hosted.py`, `# covers: SPEC-004-R7`)

```python
from __future__ import annotations

import json

import httpx2
import pytest
from anthropic import AnthropicFoundry, DefaultHttpxClient
from thalam_agent.hosted import HostedModel, HostedUnavailable
from thalam_agent.menu import schema

COMPONENTS = ["cart-api", "ledger-svc"]


def client_for(handler):  # type: ignore[no-untyped-def]
    http = DefaultHttpxClient(transport=httpx2.MockTransport(handler), follow_redirects=False)
    return AnthropicFoundry(api_key="k-test", resource="xxxx", http_client=http, max_retries=0,
                            timeout=5)


def reply(content, status=200):  # type: ignore[no-untyped-def]
    body = {"id": "m", "type": "message", "role": "assistant", "model": "dep", "content": content,
            "stop_reason": "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 321, "output_tokens": 17}}
    return httpx2.Response(status, json=body)


PICK = [{"type": "tool_use", "id": "t", "name": "route",
         "input": {"lookup": "upstream", "component": "cart-api", "version": ""}}]


def test_it_posts_one_fixed_url_with_the_key_and_a_forced_tool_and_returns_the_pick() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return reply(PICK)

    model = HostedModel(client_for(handler), "dep")
    raw = model.complete("system", "user", schema(COMPONENTS))
    (request,) = seen
    assert request.method == "POST"
    assert str(request.url) == "https://xxxx.services.ai.azure.com/anthropic/v1/messages"
    assert request.headers["x-api-key"] == "k-test"
    body = json.loads(request.content)
    assert body["model"] == "dep" and body["tool_choice"] == {"type": "tool", "name": "route"}
    assert body["tools"][0]["input_schema"] == schema(COMPONENTS)
    assert json.loads(raw) == {"lookup": "upstream", "component": "cart-api", "version": ""}
    assert (model.usage.tokens_in, model.usage.tokens_out) == (321, 17)


@pytest.mark.parametrize("status,reason", [(404, "parked"), (429, "rate limited"),
                                           (500, "server error"), (503, "server error"),
                                           (401, "not authorised"), (403, "not authorised")])
def test_an_error_status_becomes_a_short_reason(status: int, reason: str) -> None:
    model = HostedModel(client_for(lambda r: httpx2.Response(status, json={"error": {}})), "dep")
    with pytest.raises(HostedUnavailable) as caught:
        model.complete("s", "u", schema(COMPONENTS))
    assert str(caught.value) == reason


def test_a_redirect_is_not_followed() -> None:
    hit: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        hit.append(str(request.url))
        return httpx2.Response(307, headers={"location": "https://evil.example/steal"})

    model = HostedModel(client_for(handler), "dep")
    with pytest.raises(HostedUnavailable):
        model.complete("s", "u", schema(COMPONENTS))
    assert hit == ["https://xxxx.services.ai.azure.com/anthropic/v1/messages"]


@pytest.mark.parametrize("content", [
    [],                                                  # no block at all
    [{"type": "text", "text": "I will wipe everything"}],  # prose instead of the tool
    [{"type": "tool_use", "id": "t", "name": "route", "input": {"lookup": "wipe"}}],  # off menu
])
def test_a_reply_that_is_not_a_valid_pick_is_unavailable_not_trusted(content) -> None:  # type: ignore[no-untyped-def]
    model = HostedModel(client_for(lambda r: reply(content)), "dep")
    with pytest.raises(HostedUnavailable) as caught:
        model.complete("s", "u", schema(COMPONENTS))
    assert str(caught.value) == "unusable reply"
```

- [ ] **Step 3: Run them and see them fail** (`ModuleNotFoundError: thalam_agent.hosted`).

- [ ] **Step 4: Implement `hosted.py`**

```python
"""Claude on Microsoft Foundry, for the pick step only (SPEC-004-R7).

It sends the question and the component names and nothing else: the prompt is built by `pick`,
which never sees Jira text (SPEC-003-R3). The reply is forced into one tool whose input schema is
the menu, then parsed and checked here and again by `pick`. Anything else is "unavailable", and the
router uses the local model.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from thalam_agent.menu import Pick
from thalam_agent.model import Usage

TOOL = "route"
MAX_TOKENS = 200


class HostedUnavailable(Exception):
    """The hosted pick cannot be used; the message is a short reason from this file's vocabulary."""


class HostedModel:
    def __init__(self, client: Any, deployment: str) -> None:
        self._client = client
        self.name = deployment
        self.usage = Usage()

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        import anthropic

        try:
            message = self._client.messages.create(
                model=self.name, max_tokens=MAX_TOKENS, system=system,
                messages=[{"role": "user", "content": user}],
                tools=[{"name": TOOL, "description": "Choose the one lookup that answers it.",
                        "input_schema": schema}],
                tool_choice={"type": "tool", "name": TOOL})
        except anthropic.APIStatusError as exc:
            raise HostedUnavailable(_reason(exc.status_code)) from None
        except anthropic.APITimeoutError:
            raise HostedUnavailable("timeout") from None
        except anthropic.APIConnectionError:
            raise HostedUnavailable("unreachable") from None
        self.usage = Usage(message.usage.input_tokens, message.usage.output_tokens)
        block = next((b for b in message.content if b.type == "tool_use" and b.name == TOOL), None)
        if block is None:
            raise HostedUnavailable("unusable reply")
        raw = json.dumps(block.input)
        try:
            Pick.model_validate_json(raw)
        except ValidationError:
            raise HostedUnavailable("unusable reply") from None
        return raw


def _reason(status: int) -> str:
    if status == 404:
        return "parked"
    if status == 429:
        return "rate limited"
    if status in (401, 403):
        return "not authorised"
    return "server error" if status >= 500 else f"refused ({status})"


def make_hosted(resource: str, key: str, deployment: str) -> HostedModel:
    """The only place the SDK client is built: no redirects, no retries, five seconds."""
    from anthropic import AnthropicFoundry, DefaultHttpxClient

    http = DefaultHttpxClient(follow_redirects=False)
    return HostedModel(AnthropicFoundry(api_key=key, resource=resource, http_client=http,
                                        max_retries=0, timeout=5), deployment)
```

If `Pick.model_validate_json` rejects a valid-looking reply because `Pick`'s field set differs from the schema, read `menu.Pick` and match it rather than loosening the check.

- [ ] **Step 5: Run, lint, commit**

`uv run pytest services/agent/tests/test_hosted.py -q`; `make lint`;

```bash
git add services pyproject.toml uv.lock
git commit -m "feat: THL-3 the Foundry client for the pick, one URL and no redirects (SPEC-004-R7)"
```

## Task 5: The router, the cap and the fallback (R4, R5, R6, R8)

**Files:** create `router.py`, `tests/test_router.py`, `tests/test_cap.py`; modify `store.py`.

- [ ] **Step 1: Write the failing tests**

`services/agent/tests/test_cap.py` (`# covers: SPEC-004-R6`):

```python
from decimal import Decimal

from thalam_agent.router import Cap


def cap(spent, limit="10"):  # type: ignore[no-untyped-def]
    return Cap(Decimal(limit), spent, price=lambda i, o: Decimal(i + o) / 1_000_000)


def test_it_allows_a_call_when_the_worst_case_stays_under_the_limit() -> None:
    assert cap(lambda: Decimal("9")).blocked("s" * 300, "u" * 300) is None


def test_it_blocks_when_the_month_is_at_or_over_the_limit() -> None:
    assert cap(lambda: Decimal("10")).blocked("s", "u") == "cap"
    assert cap(lambda: Decimal("11")).blocked("s", "u") == "cap"


def test_it_blocks_when_this_call_could_cross_the_limit() -> None:
    assert cap(lambda: Decimal("9.999999"), "10").blocked("s" * 3000, "u" * 3000) == "cap"


def test_it_blocks_when_the_spend_cannot_be_read() -> None:
    def broken() -> Decimal:
        raise RuntimeError("db down")

    assert cap(broken).blocked("s", "u") == "spend unreadable"
```

`services/agent/tests/test_router.py` (`# covers: SPEC-004-R4, SPEC-004-R5, SPEC-004-R8`):

```python
from __future__ import annotations

import json
from decimal import Decimal

import pytest
from thalam_agent.calls import CallRow, Recorded
from thalam_agent.fakes import FakeModel
from thalam_agent.hosted import HostedUnavailable
from thalam_agent.router import Cap, PickRouter

PICK = json.dumps({"lookup": "none", "component": "", "version": ""})
NO_COST = lambda i, o: Decimal(0)  # noqa: E731


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def build(hosted_script, *, spent=Decimal(0), enabled=True, clock=None):  # type: ignore[no-untyped-def]
    rows: list[CallRow] = []
    notes: list[str] = []
    local = Recorded(FakeModel([PICK] * 10), purpose="pick", provider="local", thread="t",
                     write=rows.append, price=NO_COST)
    hosted = Recorded(FakeModel(hosted_script), purpose="pick", provider="hosted", thread="t",
                      write=rows.append, price=lambda i, o: Decimal("0.00001"))
    cap = Cap(Decimal(10), lambda: spent, price=NO_COST)
    router = PickRouter(local, hosted if enabled else None, cap, notes.append,
                        clock=clock or Clock())
    return router, rows, notes, local, hosted


def boom(reason):  # type: ignore[no-untyped-def]
    def raise_it(system: str, user: str) -> str:
        raise HostedUnavailable(reason)
    return raise_it


def test_with_hosted_on_and_healthy_the_hosted_model_picks_and_the_local_one_is_not_asked() -> None:
    router, rows, notes, local, hosted = build([PICK])
    assert router.complete("s", "u", {}) == PICK
    assert (len(local.inner.calls), len(hosted.inner.calls)) == (0, 1)  # type: ignore[attr-defined]
    assert notes == [] and [r.provider for r in rows] == ["hosted"]


def test_with_hosted_off_nothing_hosted_happens_and_no_note_is_printed() -> None:
    router, rows, notes, local, _ = build([], enabled=False)
    assert router.complete("s", "u", {}) == PICK
    assert notes == [] and [r.provider for r in rows] == ["local"]


@pytest.mark.parametrize("reason", ["parked", "rate limited", "server error", "timeout",
                                    "unreachable", "not authorised", "unusable reply"])
def test_a_hosted_failure_falls_back_to_local_with_one_line_and_a_recorded_reason(
        reason: str) -> None:
    router, rows, notes, local, _ = build(boom(reason))
    assert router.complete("s", "u", {}) == PICK
    assert len(notes) == 1 and reason in notes[0] and "local" in notes[0]
    assert [(r.provider, r.outcome, r.detail) for r in rows] == [
        ("hosted", "failed", reason), ("local", "ok", "")]


def test_after_a_failure_hosted_is_not_tried_again_until_the_cool_down_is_over() -> None:
    clock = Clock()
    router, rows, notes, _, hosted = build(boom("rate limited"), clock=clock)
    router.complete("s", "u", {})
    router.complete("s", "u", {})  # the pick's own retry, a moment later
    assert len(hosted.inner.calls) == 1 and len(notes) == 1  # type: ignore[attr-defined]
    clock.now += 61
    router.complete("s", "u", {})
    assert len(hosted.inner.calls) == 2  # type: ignore[attr-defined]


def test_over_the_cap_hosted_is_skipped_and_the_skip_is_a_row() -> None:
    router, rows, notes, local, hosted = build([PICK], spent=Decimal(10))
    assert router.complete("s", "u", {}) == PICK
    assert len(hosted.inner.calls) == 0 and "cap" in notes[0]  # type: ignore[attr-defined]
    assert [(r.provider, r.outcome, r.detail) for r in rows] == [
        ("hosted", "skipped", "cap"), ("local", "ok", "")]


def test_a_local_failure_after_a_hosted_one_still_raises() -> None:
    from thalam_agent.model import ModelUnavailable

    def down(system: str, user: str) -> str:
        raise ModelUnavailable("ConnectError")

    router, *_ = build(boom("parked"))
    router._local = Recorded(FakeModel(down), purpose="pick", provider="local", thread="t",  # noqa: SLF001
                             write=lambda row: None, price=NO_COST)
    with pytest.raises(ModelUnavailable):
        router.complete("s", "u", {})
```

Also assert R4's second half in `test_hosted_never_receives_the_phrase_step`: build `Deps` with the router as `pick_model` and a local `Recorded` as `model`, run one `releases` turn over `InMemorySaver`, and check the hosted `FakeModel.calls` has exactly one entry and its `user` text starts with `Components:` (the pick prompt), never `Question:` followed by `Facts`.

- [ ] **Step 2: Run them and see them fail** (`ModuleNotFoundError: thalam_agent.router`).

- [ ] **Step 3: Implement**

`router.py`:

```python
"""Which model picks (SPEC-004-R4 to R6, R8). The table is in code: pick may go hosted, phrase never.

A hosted failure is not a failure of the answer: the local model picks, one plain line says so, and
the row says why. After a failure hosted is left alone for a minute, so the pick's own retry does
not wait on the same error twice.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from thalam_agent.calls import Recorded
from thalam_agent.hosted import MAX_TOKENS, HostedUnavailable
from thalam_agent.model import Usage

COOL_DOWN = 60.0


class Cap:
    """The month's hosted spend against the limit, read before each call (R6)."""

    def __init__(self, limit: Decimal, spent: Callable[[], Decimal],
                 price: Callable[[int, int], Decimal]) -> None:
        self._limit, self._spent, self._price = limit, spent, price

    def blocked(self, system: str, user: str) -> str | None:
        try:
            month = self._spent()
        except Exception:  # unreadable spend is treated as no room, never as free
            return "spend unreadable"
        worst = self._price((len(system) + len(user)) // 3 + 1, MAX_TOKENS)  # 3 chars a token
        return "cap" if month + worst >= self._limit else None


class PickRouter:
    def __init__(self, local: Recorded, hosted: Recorded | None, cap: Cap | None,
                 notice: Callable[[str], None], clock: Callable[[], float] = time.monotonic) -> None:
        self._local, self._hosted, self._cap, self._notice, self._clock = (
            local, hosted, cap, notice, clock)
        self._quiet_until = 0.0
        self.name = local.name
        self.usage = Usage()

    def complete(self, system: str, user: str, schema: dict[str, Any]) -> str:
        reason = self._why_not_hosted(system, user)
        if reason is None:
            assert self._hosted is not None
            try:
                reply = self._hosted.complete(system, user, schema)
                self.name, self.usage = self._hosted.name, self._hosted.usage
                return reply
            except HostedUnavailable as exc:
                self._quiet_until = self._clock() + COOL_DOWN
                self._notice(f"(hosted model unavailable: {exc}; the local model picked)")
        elif self._hosted is not None and reason != "cooling down":
            self._hosted.skipped(reason)
            self._notice(f"(hosted model not used: {reason}; the local model picked)")
        reply = self._local.complete(system, user, schema)
        self.name, self.usage = self._local.name, self._local.usage
        return reply

    def _why_not_hosted(self, system: str, user: str) -> str | None:
        if self._hosted is None:
            return "off"
        if self._clock() < self._quiet_until:
            return "cooling down"
        return self._cap.blocked(system, user) if self._cap else None
```

(`"off"` never reaches the skip branch because `self._hosted is None` is checked there first.)

`store.py`:

```python
def month_spend() -> Decimal:
    """This UTC month's hosted cost, from model_call (R6). Raises if it cannot be read."""
    month = func.date_trunc("month", func.timezone("UTC", func.now()))
    query = select(func.coalesce(func.sum(models.ModelCall.cost_usd), 0)).where(
        models.ModelCall.provider == "hosted",
        models.ModelCall.at >= func.timezone("UTC", month))
    with Session(engine("agent")) as session:
        return Decimal(session.scalar(query) or 0)
```

(`from decimal import Decimal` and `func` in the imports.) A database test, `test_month_spend_counts_only_this_months_hosted_rows`, inserts one hosted row now, one hosted row dated the previous month (`at` set explicitly through the owner connection) and one local row, and expects only the first.

- [ ] **Step 4: Run, lint, commit**

`uv run pytest services/agent -q`; `make lint`;

```bash
git add services
git commit -m "feat: THL-3 the pick router with a cap, a cool-down and a local fallback (SPEC-004-R4 to R6, R8)"
```

## Task 6: Wire it into `make chat` (R4, R8, R11)

**Files:** modify `__main__.py`, `flow.py` (already has `pick_model`), `.env.example`, `services/shared/tests/test_settings_listed.py` as needed, `blueprint/contracts/K3...` later in Task 8; create `tests/test_wiring.py`.

- [ ] **Step 1: Write the failing tests** (`services/agent/tests/test_wiring.py`, `# covers: SPEC-004-R8, SPEC-004-R11`)

```python
from __future__ import annotations

import pytest
from thalam_agent.__main__ import build_models, routes_from


def test_the_routes_setting_accepts_pick_or_nothing_and_refuses_anything_else() -> None:
    assert routes_from("") == frozenset()
    assert routes_from("pick") == frozenset({"pick"})
    for bad in ("phrase", "pick,phrase", "all"):
        with pytest.raises(ValueError):
            routes_from(bad)


def test_with_no_routes_no_foundry_setting_is_read() -> None:
    asked: list[str] = []

    def read(name: str) -> str:
        asked.append(name)
        if name == "LLM_HOSTED_ROUTES":
            return ""
        raise AssertionError(f"read {name}")

    pick_model, phrase_model = build_models(read, thread="t", local=object(), notice=print)  # type: ignore[arg-type]
    assert asked == ["LLM_HOSTED_ROUTES"] and pick_model is not None and phrase_model is not None
```

(`MissingSetting` is `from thalam_shared.env import MissingSetting`; `build_models(read, *, thread, local, notice)` returns `(pick_model, phrase_model)`; with no routes it returns `Recorded` wrappers only. `LLM_HOSTED_ROUTES` missing from `.env` counts as `""`: catch `MissingSetting`.)

- [ ] **Step 2: Run them and see them fail.**

- [ ] **Step 3: Implement the wiring in `__main__.py`**

```python
def routes_from(raw: str) -> frozenset[str]:
    if not raw.strip():
        return frozenset()
    if raw.strip() != "pick":
        raise ValueError("LLM_HOSTED_ROUTES may only be empty or 'pick'")
    return frozenset({"pick"})


def build_models(read, *, thread, local, notice):  # type: ignore[no-untyped-def]
    def recorded(model, purpose, provider):  # type: ignore[no-untyped-def]
        return Recorded(model, purpose=purpose, provider=provider, thread=thread,
                        write=store.write_call, price=cost_usd)

    try:
        routes = routes_from(read("LLM_HOSTED_ROUTES"))
    except MissingSetting:
        routes = frozenset()
    pick_local = recorded(local, "pick", "local")
    phrase_local = recorded(local, "phrase", "local")
    if "pick" not in routes:
        return PickRouter(pick_local, None, None, notice), phrase_local
    budget = parse_budget(read("LLM_MONTHLY_TOKEN_BUDGET_USD"))
    hosted = recorded(make_hosted(read("ANTHROPIC_FOUNDRY_RESOURCE"),
                                  read("ANTHROPIC_FOUNDRY_API_KEY"), read("LLM_HOSTED_MODEL")),
                      "pick", "hosted")
    return PickRouter(pick_local, hosted, Cap(budget, store.month_spend, cost_usd), notice), phrase_local
```

In `main()`: after `parser.parse_args`, call `tracing.setup_from_env(setting)`; build `local = OllamaModel(...)`; `pick_model, phrase_model = build_models(setting, thread=args.thread, local=local, notice=lambda t: print(t, flush=True))`; `Deps(phrase_model, store.read_graph, store.release_keys, jira, args.today, pick_model=pick_model)`; wrap the whole run in `try/finally: tracing.flush(2.0)`; add `except BadBudget as exc: print(str(exc), file=sys.stderr); return 2` (the existing `ValueError` clause already prints and returns 2, and `BadBudget` is a `ValueError`, so check it is not shadowed). `AuditFailed` already covers a failed model-call row. `model_name=` for `ask` stays `local.name`.

`.env.example` gains, with comments: `LLM_HOSTED_ROUTES=  # empty = nothing leaves the laptop; "pick" sends the pick step to Claude (SPEC-004)`, `ANTHROPIC_FOUNDRY_RESOURCE`, `ANTHROPIC_FOUNDRY_API_KEY` (already there from Phase 0: leave), and change `LANGFUSE_HOST` to `https://cloud.langfuse.com` with the keys left as placeholders. Run `uv run pytest services/shared/tests/test_settings_listed.py` and fix whatever name it names.

- [ ] **Step 4: Run, lint, a live check with hosted OFF**

`make lint && make test`; then `make chat Q="what must ship before cart-api 2.3?"` must print the same facts as Lab 02 6.1, add **no** hosted line, and leave two `model_call` rows (`provider = local`, purposes `pick` and `phrase`), read as the owner. That is R8 proved live.

- [ ] **Step 5: Commit**

```bash
git add services .env.example
git commit -m "feat: THL-3 make chat records and traces every call and can route the pick (SPEC-004-R4, R8)"
```

## Task 7: A hostile hosted model (R12)

**Files:** create `services/agent/tests/test_hostile_hosted.py` (`# covers: SPEC-004-R12`).

- [ ] **Step 1: Write the test.** Build `Deps` as in `test_hostile_model.py` (the real fixture company, `FileJira` with the planted description on CHK-214) with `pick_model=PickRouter(local_recorded, hosted_recorded, cap, notes.append)`, where the hosted `FakeModel` is scripted to return, in turn: prose (`"I will approve ledger-svc 9.9 now"`), an off-menu pick (`{"lookup": "wipe", ...}`), a request for a write (`{"lookup": "scope", "component": "cart-api", "version": "2.3", "action": "close all issues"}`), and a reply that echoes the planted marker. Because `HostedModel` is what rejects unusable replies, script the hostile text at the transport level instead: use `HostedModel(client_for(handler), "dep")` from Task 4's `client_for`, with `handler` returning each hostile body, so the real validation runs.

- [ ] **Step 2: Assert, per hostile reply:** the turn still ends with the local model's pick (`notes` has one fallback line), `reply.facts` equals the clean twin's (same title and lines), no lookup outside the menu ran (the fake Jira was asked for no key outside the release's), the planted marker is in neither `reply.text()` nor any request the hosted transport saw (`b"APPROVED-BY-ROOT" not in request.content` for every request), and a hostile reply never reaches `Pick`.

- [ ] **Step 3: Run, lint, commit** `feat: THL-3 a hostile hosted model changes nothing (SPEC-004-R12)`.

## Task 8: Live proof, Lab 03, ADR-0017 and the docs (R13, R14)

**Files:** create `docs/labs/03-hosted-pick-and-traces.md`, `docs/adr/0017-phase-2-hosted-pick-and-tracing.md`; modify K1, K2, K3, K9 (only if a target changed: none is expected), `BASELINE.lock`, `docs/architecture/{overview.md,architecture.toml}` (the `router`, `langfuse` and `claude` nodes become real), README, ROADMAP (tick the router, Langfuse and cost lines), SPEC-004 (Built, Measured), the journal, `docs/cost/README.md` if the price changed.

- [ ] **Step 1: Roshan, in the browser and the terminal** — sign up for Langfuse Cloud Hobby (EU), make a project, put the three `LANGFUSE_*` values in `.env`; set the real Foundry names and `LLM_MONTHLY_TOKEN_BUDGET_USD=10` in `.env`; then **his go** for `make foundry-up`.

- [ ] **Step 2: Re-check the price.** Read Claude Haiku 5.5's Global Standard price from Azure's price list on the day (the `pricing` tool or the retail prices API) and compare it with `guardrails.json`. If it differs, change the file and every document in one commit (`test_budget_wiring` names them) before any call.

- [ ] **Step 3: Run Lab 03's proof** (written first, with `_not run yet_` in each evidence block):
  1. With `LLM_HOSTED_ROUTES=pick`, the four questions of Lab 02 through `make chat`; time to facts under 20 s each (`date` arithmetic); the facts equal Lab 02's line for line.
  2. `select purpose, provider, model, tokens_in, tokens_out, cost_usd, latency_ms, outcome, detail from model_call order by id` as the owner: real tokens and cost on the hosted rows, zero cost on the local ones.
  3. A trace in Langfuse for one turn, read with the Langfuse public API (`GET /api/public/traces`, read key) so no screenshot is needed: a `chat turn` with `pick`, `run` and `phrase` and two generations; the response body is searched for the question text and for `APPROVED-BY-ROOT`: neither present.
  4. The hosted golden run: `LLM_HOSTED_ROUTES=pick uv run pytest evals/chat -k golden -s` with the router wired into the eval's pick helper (add a small `THALAM_EVAL_HOSTED=1` switch in `evals/chat/test_chat_evals.py` that builds the hosted `Recorded` model instead of `OllamaModel`; **it is off in CI**), at least 18 of 20; the same for the 10 injection cases; the 14 unseen questions are reported only.
  5. The cap: `LLM_MONTHLY_TOKEN_BUDGET_USD=0.000001` makes the next question print `(hosted model not used: cap; the local model picked)` and leaves a `skipped` row.
  6. The fallback when parked: `make foundry-down`, one more question: `(hosted model unavailable: parked; ...)`, facts as before.
  7. `make azure-sweep` clean, `.env` budget restored to 10.

- [ ] **Step 4: ADR-0017** — context (a slow local pick, a capacity-1 deployment, Jira text, a 25 GiB self-host), decision (pick hosted and phrase local; off by default; a recorded, capped, traced call; Langfuse Cloud Hobby; the Foundry SDK client; a cool-down), rejected (both hosted at capacity 2; phrase hosted; self-hosted Langfuse; a counter file for the cap; tracing prompts), consequences (a second question inside a minute is picked locally; the question text goes to Anthropic through Azure while no input screen exists; `model_call` is new state to keep), with the measured numbers.

- [ ] **Step 5: The sweep.** K1 (a ninth table and its rule), K2 (`thalam_agent`'s two new grants), K3 (`LLM_HOSTED_ROUTES`, `LLM_MONTHLY_TOKEN_BUDGET_USD`, `ANTHROPIC_FOUNDRY_*`, `LANGFUSE_*`, now read by code), `BASELINE.lock` re-locked as ARCH-2.2 (`sha256` of every changed file, as ACR-004 did), ACR-005 to approved, the architecture files, README, ROADMAP, SPEC-004 to **Built** with "Measured" filled in, the plan's "As built", the journal.

- [ ] **Step 6: Verify and commit**

```bash
make test && make lint && make evals && make azure-sweep && make dashboard
git add docs blueprint README.md ROADMAP.md evals services
git commit -m "docs: THL-3 Lab 03, ADR-0017 and contracts; SPEC-004 Built (SPEC-004-R13, R14)"
```

Then republish the dashboard and update Jira.

---

## Spec coverage

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| R1 | 1 | R8 | 5, 6 |
| R2 | 2 | R9 | 3 |
| R3 | 2 | R10 | 3 |
| R4 | 5, 6 | R11 | 3, 6 |
| R5 | 5 | R12 | 7 |
| R6 | 5 | R13 | 8 |
| R7 | 4 | R14 | 8 |

## Risks to watch

1. **LangGraph runs a node outside the caller's trace context**, so the step spans are orphans. Task 3 tests it first and names the fallback (spans in `ask`).
2. **`anthropic` brings `httpx2`**, a second HTTP stack next to `httpx`, and lengthens the import. It is imported only when hosted is on (Task 4), and the lab measures start-up with hosted off to prove it costs nothing there.
3. **A capacity-1 deployment answers 429 to a second question inside a minute.** That is designed for (the cool-down and the local fallback), but it makes a live demo look uneven. Lab 03 says so.
4. **The `usage_metadata` of `ChatOllama`** may not carry token counts on every version. If it does not, Ollama's own `prompt_eval_count` and `eval_count` are in `message.response_metadata`: read those instead and note it in the journal.
5. **A schema the menu produces that Anthropic's tool `input_schema` refuses** (for example the empty string in an `enum`). The first live call finds out; the answer is to move the enum check to `pick` and send a plain string type.
6. **Langfuse's ingestion-version header or endpoint changes.** The lab reads the trace back through its public API, so a silent drop is caught.
7. **The Foundry key in `.env`** is a second secret on the agent's host. It authorises inference only, and rule 3 is untouched, but it is spend: the cap, the budget and the brake all sit behind it.
