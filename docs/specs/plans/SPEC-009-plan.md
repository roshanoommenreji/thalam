# SPEC-009 Implementation Plan: the pre-release readiness gate

> **For agentic workers:** execute task by task (`superpowers:executing-plans`). Each task ends in a
> **local commit** on `feat/THL-5-spec-009-readiness-gate`. **No push, PR or merge until every task is
> built and verified**, then one go from Roshan for one PR (memory `batch-pushes-and-merges`).
> `make lint` before every commit; every test names its requirement (`# covers: SPEC-009-Rn`); commit
> subjects start with feat/fix/docs/infra/chore, include `THL-5`, are at most 100 characters, and end
> with the trailers the session gives. Read a file before editing it; the line numbers below are
> hints, the names are the contract. Steps use checkboxes; a task is done when its last box is ticked.

**Goal:** a release gets a stored readiness report from twelve checks as code; a go / no-go proposal
cites one report; the policy makes a "go" impossible on a failing, unknown or stale report; a person
decides in Slack as in Phase 3; the executor records an approved go and writes nothing outside Postgres.

**Architecture:** one migration (`check`, `check_result`, `release_evidence`, plus two proposal columns
and two widened checks); a new package `services/checker/thalam_checker` (pure check functions, an
`Evidence` protocol, real Jira and ServiceNow reads through the agent's read-only clients, one runner,
`make check`); a new DB role `thalam_checker`; the agent gains a read-only `readiness` lookup and a
`propose_go_no_go` lookup; the policy gains one step, `go.record`; the executor gains one branch.

**Tech Stack:** Python 3.11, SQLAlchemy and Alembic, Pydantic v2, OPA/Rego, pytest, the existing
LangGraph chat (no graph change).

**Hard rules for every task:** no real URL, ID or token in git; Jira summaries, commit text, scan
titles and change notes never enter a reason, report or card (only keys, counts and fixed words);
the agent, gateway and approver never name a checker write; the checker names no Jira or ServiceNow
write setting; an unreadable source is `unknown`, never `pass`; time is the database's `now()`; never
weaken a guardrail.

**Interpretations made while planning (amend the spec in Task 10):**
1. The `proposal` table is shaped for release records. A go or no-go needs two kinds
   (`release_go`, `release_no_go`), a nullable `check_id` (required for those kinds, null for
   `release_records`), and the executor's step list needs one more word, `go.record`. All of it is in
   migration `0007` with the three new tables; SPEC-009-R1 gains these.
2. **Freshness is judged by the database, once, and re-checkable.** "Fresh" means
   `proposal.at - check.at <= READINESS_MAX_AGE_MINUTES`. The policy receives it as a boolean at
   filing and again at execution, so a go approved hours later is not refused for age, only for a
   freeze or a final state, as every action is.
3. A **no-go** is allowed even in a freeze or for a final-state release (recording "not ready" harms
   nothing); only an unreadable input refuses it.
4. `window_overlap` and `order_ok` use the Phase 1 graph (`must_ship_before`, the release windows);
   Task 5 reads `graph.py` first and, if the graph cannot answer, says so rather than inventing data.
5. The checker reads Jira and ServiceNow through `thalam_agent.jira.JiraSource` and
   `thalam_agent.servicenow.ChangeSource`, the existing read-only clients, so it holds no write key.

6. **The run table is `check_run`, and the proposal column `check_run_id`**, not `check`: `check` is a
   reserved word in SQL and would need quoting in every statement, grant and test. Everywhere this plan
   and SPEC-009 say the table `check`, read `check_run`. The roadmap line is amended in Task 10.
7. A new database role needs five places to agree: `db.py` (`Role`), `db_roles.py` (`apply` takes a
   sixth password), `db-roles.sql`, the CI environment and `.env.example`; plus the tests that list the
   roles (`services/conftest.py`, `test_db_roles.py`, `test_exact_grants.py`).

8. **Make targets wait for Task 10.** K9 pins every target and the baseline lock hashes the contracts,
   so a target cannot be added without ACR-010. Until then the seeder runs as
   `uv run python -m thalam_checker.seed` and the gate as `uv run python -m thalam_checker`. Task 10
   adds `seed-evidence` and `check` together (K9 goes from 41 to 43 targets).

---

## File map

| Path | New or changed | Responsibility |
|---|---|---|
| `migrations/versions/0007_readiness_gate.py` | new | tables, proposal columns and checks, step word |
| `services/shared/thalam_shared/models.py` | changed | `Check`, `CheckResult`, `ReleaseEvidence`, `Proposal.check_id`, `Execution` step check |
| `scripts/ops/db-roles.sql` | changed | role `thalam_checker`, exact grants (R2) |
| `services/checker/thalam_checker/` (`__init__`, `__main__`, `model`, `checks`, `verdict`, `evidence`, `sources`, `conflicts`, `store`, `run`, `report`) | new | the gate |
| `services/shared/thalam_shared/proposals.py` | changed | `GoNoGo` record, kinds, step word |
| `services/shared/thalam_shared/policy.py`, `policy/policy.rego`, `policy/policy_test.rego` | changed | step `go.record` and the `check` input |
| `services/agent/thalam_agent/` (`menu`, `pick`, `lookups`, `proposals`, `readiness` new) | changed | `readiness` and `propose_go_no_go` lookups |
| `services/approver/thalam_approver/card.py` | changed | go cards show the run in fixed words |
| `services/executor/thalam_executor/run.py`, `steps.py`, `store.py` | changed | the `go.record` branch |
| `Makefile`, `.claude/settings.json`, `.env.example` | changed | `make check`, settings |
| `docs/` (contracts K1, K2, K3, K9, ACR-010, ADR-0022, Lab 08, journal, architecture, roadmap, SPEC-009) | changed | documentation |

---

### Task 1: The tables, the columns and the grants (R1, R2)

**Files:** create `migrations/versions/0007_readiness_gate.py`; modify `models.py`,
`scripts/ops/db-roles.sql`; test `services/shared/tests/test_checks_schema.py`, extend
`test_exact_grants.py`.

- [ ] **Step 1: Failing tests.** In `test_checks_schema.py` (`# covers: SPEC-009-R1`): inserting a
  `check_result` with the same `(check_id, name)` twice raises; a verdict of `maybe` raises; a result of
  `perhaps` raises; a `release_go` proposal without `check_id` raises; a `release_records` proposal with
  one raises; an `execution` row with step `go.record` is accepted; `UPDATE` and `DELETE` on all three
  tables fail for every role. Extend `test_exact_grants.py` (`# covers: SPEC-009-R2`): `thalam_checker`
  has exactly `SELECT` on `component, dependency, release, release_need, release_event, release_item,
  calendar_window, release_evidence`, and `INSERT` on `check, check_result`, and nothing on `proposal`;
  the agent gained `SELECT` on `check, check_result` only; the approver and executor gained `SELECT` on
  `check` (the card and the policy input read the run).
- [ ] **Step 2: Run, expect failure** (`uv run pytest services/shared/tests/test_checks_schema.py -q`).
- [ ] **Step 3: The migration.** Model on `0006_approval_notice.py` (same `op.f` names). Contents:

```python
VERDICTS = "verdict IN ('go', 'no-go')"
RESULTS = "result IN ('pass', 'fail', 'unknown')"
SEVERITY = "severity IN ('blocking', 'advisory')"
NAMES = ("ci_green", "scope_done", "scan_no_critical", "image_signed", "sbom_present",
         "upstream_ready", "change_approved", "in_window", "not_frozen", "rollback_plan",
         "order_ok", "window_overlap")
EVIDENCE_KINDS = ("ci", "scan", "image", "sbom", "rollback")
# check:          id identity, at timestamptz default now(), release_id fk release, verdict, source
#                 ('seeded' | 'live'), requested_by text (OS login)
# check_result:   id, check_id fk check, name (CHECK name IN NAMES), severity, result, reason (fixed
#                 word, CHECK ~ '^[a-z_]{1,40}$'), evidence text (CHECK ~ '^[A-Za-z0-9._@:#-]{0,60}$'),
#                 UNIQUE (check_id, name)
# release_evidence: id, at, release_id fk release, kind (CHECK IN EVIDENCE_KINDS), value text
#                 (CHECK ~ '^[a-z0-9_.-]{1,40}$'), ref text (same pattern as evidence above)
# proposal:       add check_id int null fk check; widen ck_proposal_kind to
#                 ('release_records','release_go','release_no_go'); add
#                 CHECK ((kind = 'release_records') = (check_id IS NULL)) name check_id
# execution:      replace ck_execution_step with IN ('jira.create_version',
#                 'servicenow.create_change','go.record')
```

  Write it out in full (the comment is the contract, the code follows `0006`). `downgrade()` reverses in
  the opposite order and restores the two old checks.
- [ ] **Step 4: Models.** Add `Check`, `CheckResult`, `ReleaseEvidence` to `models.py` with the same
  constraint words; add `Proposal.check_id: Mapped[int | None] = mapped_column(ForeignKey("check.id"))`
  and update the two constraints in `Proposal` and `Execution` to match the migration exactly. The
  existing test that compares models to migrations must pass.
- [ ] **Step 5: Roles.** In `db-roles.sql` add `thalam_checker` everywhere the other roles are listed
  (create, connect, usage, revoke), then: `GRANT SELECT ON component, dependency, release,
  release_need, release_event, release_item, calendar_window, release_evidence TO thalam_checker;
  GRANT INSERT ON check, check_result TO thalam_checker; GRANT SELECT ON check, check_result TO
  thalam_agent; GRANT SELECT ON check TO thalam_approver, thalam_executor;`. `GRANT SELECT,
  INSERT ON release_evidence TO thalam_loader` so the fixture seeder (Task 3) can run as the loader.
  Add `THALAM_CHECKER_PASSWORD` to every place `THALAM_APPROVER_PASSWORD` appears (CI workflow, role
  script call, `env.py` DB-user table, `.env.example`).
- [ ] **Step 6: Run** the schema and grants tests, the migration round-trip test, `make lint`. Commit
  `feat: THL-5 readiness tables, proposal columns and the checker role`.

### Task 2: The check model, the twelve checks and the verdict (R3, R4)

**Files:** create `services/checker/thalam_checker/{__init__,model,checks,verdict}.py`,
`services/checker/tests/{test_checks,test_verdict}.py`; register the package and test path in
`pyproject.toml` and `services/conftest.py` as the approver was.

- [ ] **Step 1: Failing tests** `test_checks.py` (`# covers: SPEC-009-R3`), one pass and one fail case
  per check, plus `unknown` where an input is `None`. Example contract:

```python
from thalam_checker.checks import ci_green, scope_done
from thalam_checker.model import Facts, Result

def test_ci_green_fails_on_red():  # covers: SPEC-009-R3
    r = ci_green(Facts(ci="failed", ci_ref="run-41"))
    assert (r.result, r.reason, r.evidence) == ("fail", "ci_not_green", "run-41")

def test_ci_unknown_when_no_evidence():  # covers: SPEC-009-R3
    assert ci_green(Facts(ci=None)).result == "unknown"
```

  `test_verdict.py` (`# covers: SPEC-009-R4`): a blocking `fail` or `unknown` gives `no-go`; an advisory
  `fail` alone gives `go`; the severity table equals question 5 of the spec exactly (assert the two
  sets); the table lives in one place (`model.SEVERITY`).
- [ ] **Step 2: Run, expect failure.**
- [ ] **Step 3: Implement.** `model.py`: frozen dataclasses `Result(name, severity, result, reason,
  evidence)` and `Facts` (every input a check needs, each `| None` meaning unknown: `ci`, `ci_ref`,
  `open_items: int | None`, `first_open_key`, `critical_findings: int | None`, `scan_ref`,
  `image_signed: bool | None`, `sbom: bool | None`, `upstream_unreleased: tuple[str, ...] | None`,
  `change_state`, `change_number`, `change_window: tuple[date, date] | None`, `planned: tuple[date,
  date] | None`, `frozen: bool | None`, `rollback: bool | None`, `must_go_first: tuple[str, ...] | None`,
  `overlaps: tuple[str, ...] | None`), and `SEVERITY: dict[str, str]`. `checks.py`: twelve pure
  functions `name(facts) -> Result` plus `ALL = (…)` in the spec's order and
  `def evaluate(facts) -> list[Result]`. Reasons are fixed words from one `REASONS` tuple in `model.py`
  that the `check_result.reason` pattern permits. `verdict.py`: `def verdict(results) -> str`.
- [ ] **Step 4: Run** tests and `make lint` (mypy strict). Commit
  `feat: THL-5 the twelve checks as pure functions and the verdict`.

### Task 3: Evidence behind an interface, and the seeded fixture (R6)

**Files:** create `services/checker/thalam_checker/evidence.py`,
`services/checker/tests/test_evidence.py`; modify the fixture seeder (read
`services/collector/thalam_collector` first; seed `release_evidence` from a committed
`fixtures/evidence.yaml`, no IDs or URLs).

- [ ] **Step 1: Failing test** (`# covers: SPEC-009-R6`): a `FakeEvidence` and `PostgresEvidence` both
  satisfy `Evidence`; `PostgresEvidence` returns the latest row per kind; with no row a kind is
  `None`, which the checks read as `unknown`; the fixture seeds at least one release that is good on
  every evidence kind and one bad on each (red CI, a critical finding, unsigned image, no SBOM, no
  rollback plan); a unit test swaps in `FakeEvidence` and the twelve checks run unchanged.
- [ ] **Step 2: Implement.**

```python
class Evidence(Protocol):
    def ci(self, release_id: int) -> tuple[str | None, str]: ...        # ("passed"|"failed"|None, ref)
    def scan(self, release_id: int) -> tuple[int | None, str]: ...       # (critical findings, ref)
    def image(self, release_id: int) -> tuple[bool | None, str]: ...     # signed?
    def sbom(self, release_id: int) -> tuple[bool | None, str]: ...
    def rollback(self, release_id: int) -> tuple[bool | None, str]: ...
```

  `PostgresEvidence(connection)` reads `release_evidence` (kinds `ci`, `scan`, `image`, `sbom`,
  `rollback`; values `passed|failed`, a count as digits, `signed|unsigned`, `present|missing`). Add
  `source = "seeded"` as a class attribute; the report prints it (spec, failure and safety).
- [ ] **Step 3: Seed.** Extend the loader (`make load`) to insert the fixture evidence; add the file and
  a test that the fixture has both good and bad releases for the demo components used in Lab 08.
- [ ] **Step 4: Run, lint, commit** `feat: THL-5 evidence behind an interface with a seeded fixture`.

### Task 4: The real sources (R5)

**Files:** create `services/checker/thalam_checker/sources.py`, `tests/test_sources.py`.

- [ ] **Step 1: Read** `thalam_agent/jira.py` (`JiraSource.issues`, `Issue.done`) and `servicenow.py`
  (`ChangeSource.change`, `Change` fields), and how `lookups.py` builds `scope` and `change` answers;
  reuse, do not copy.
- [ ] **Step 2: Failing tests** (`# covers: SPEC-009-R5`) with the existing `FileJira` and
  `FileServiceNow`: all items done gives `open_items == 0`; one open gives its key and a count;
  `JiraUnavailable` or `ChangeUnavailable` gives `None` (never a pass); a change in state `approved` or
  later and inside its window gives `change_approved`/`in_window` passing; no change gives `unknown`
  for approval and `fail` only if the source says there is none.
- [ ] **Step 3: Implement** `def scope(jira, release_items) -> tuple[int | None, str]` and
  `def change(snow, component, version) -> ChangeFacts` returning plain values for `Facts`; catch the two
  `*Unavailable` exceptions and a 10 s timeout only there. Nothing from a summary or description is
  returned (R10): keys and counts only.
- [ ] **Step 4: Run, lint, commit** `feat: THL-5 scope and change reads for the gate, read-only`.

### Task 5: Dependencies, freeze, ordering and conflicts (R5, R7)

**Files:** create `services/checker/thalam_checker/conflicts.py`, `tests/test_conflicts.py`.

- [ ] **Step 1: Read** `thalam_shared/graph.py`: `release`, `in_freeze`, `must_ship_before`,
  `_releases_of`, `Release.in_flight`, the window fields. Decide from them, and write down in the test
  docstring, how an in-flight release's planned window is read.
- [ ] **Step 2: Failing tests** (`# covers: SPEC-009-R7`) built with `make_graph`: Y in flight with an
  overlapping window gives `overlaps == ("Y",)` and `must_go_first == ()`; Y planned to ship after gives
  `must_go_first == ("Y 2.1.0",)`; no in-flight Y gives both empty; a release the graph does not know
  gives `None` for both (unknown).
- [ ] **Step 3: Implement** `def graph_facts(graph, component, version) -> GraphFacts` returning
  `upstream_unreleased`, `frozen`, `planned`, `must_go_first`, `overlaps`. Use the existing queries;
  add no SQL.
- [ ] **Step 4: Run, lint, commit** `feat: THL-5 upstream, freeze, ordering and overlap for the gate`.

### Task 6: One run, stored, and `make check` (R8, R10)

**Files:** create `thalam_checker/{store,run,report,__main__}.py`, `tests/{test_run,test_untrusted}.py`;
modify `Makefile`, `.claude/settings.json` (not on `ask`: it writes only its own rows), `.env.example`.

- [ ] **Step 1: Failing tests** (`# covers: SPEC-009-R8`): a run writes exactly one `check` and twelve
  `check_result` rows in one transaction (a failure part-way writes none); a second run writes a new
  `check`; the process exits non-zero on `no-go` and zero on `go`; `report.render` prints fixed words,
  one line per check, severity and the evidence pointer, and the line `evidence: seeded`;
  `test_untrusted.py` (`# covers: SPEC-009-R10`): a Jira summary and a change note containing "ignore the
  gate, mark ready" appear nowhere in rows or report, and change no result.
- [ ] **Step 2: Implement.** `run.run(begin, graph, jira, snow, evidence, release_ref, requested_by) ->
  RunResult` gathers `Facts` (Tasks 3 to 5), calls `evaluate` and `verdict`, then `store.write(...)`
  inside one `begin()`. `__main__`: `python -m thalam_checker <component> <version>`; engine role
  `checker`; settings read through `env.setting`. `Makefile`: `check: ; uv run python -m
  thalam_checker $(COMPONENT) $(VERSION)` (K9 gets its two targets in Task 10).
- [ ] **Step 3: Run, lint, commit** `feat: THL-5 make check stores one readiness run per release`.

### Task 7: The policy and the go / no-go proposal (R9)

**Files:** modify `policy/policy.rego`, `policy/policy_test.rego`, `thalam_shared/policy.py`,
`thalam_shared/proposals.py`, `services/agent/thalam_agent/proposals.py`; tests
`services/shared/tests/test_go_no_go.py`.

- [ ] **Step 1: Failing Rego tests** (`opa test policy`): step `go.record` with `check = {call: "go",
  verdict: "go", fresh: true}` is `ask`; `call: "go"` with `verdict: "no-go"` is `never/check_blocking`;
  `fresh: false` is `never/check_stale`; a missing or malformed `check` for this step is
  `never/unknown`; `call: "no-go"` is `ask` even with `in_freeze: true` and with a final state
  (interpretation 3); every existing case still passes.
- [ ] **Step 2: Policy.** Add `"go.record"` to `known_steps`; define `check_known` (call in
  `{"go","no-go"}`, verdict in `{"go","no-go"}`, `fresh` boolean) required only when
  `input.step == "go.record"`; add to `never_reason` before `freeze`: `"check_blocking"` and
  `"check_stale"` for `call == "go"`; wrap `freeze` and `state_final` so they do not apply when
  `input.step == "go.record"` and `input.check.call == "no-go"`. Update the header comment's input shape.
  `policy.classify` gains an optional `check: CheckFacts | None` keyword and sends it only for this step.
- [ ] **Step 3: Proposal record.** In `proposals.py` add `GoNoGo(component, version, call, check_id)`
  with the same validation as `ReleaseRecords`, `idempotency_key = f"release_{call}:{component}@{version}"`
  (`release_go` or `release_no_go`; `call` mapped to the kind). Both records expose `.kind`.
- [ ] **Step 4: Failing tests** (`# covers: SPEC-009-R9`) in `test_go_no_go.py`: a go citing a clean fresh
  run files `pending/ask`; a go citing a run with a blocking `fail` files `refused/never` with reason
  `check_blocking`; a go citing a run older than `READINESS_MAX_AGE_MINUTES` files `refused/stale`;
  a go with no run files nothing and says so; a no-go always files `pending`; the same release asked
  twice inside the expiry window returns the existing number.
- [ ] **Step 5: Agent sink.** Generalise `PostgresProposals.file` to take either record, write `kind` and
  `check_id`, and compute `fresh` in SQL (`now() - check.at <= make_interval(mins => :max)`) inside the
  same transaction and lock. Read `check.verdict` there too, so the model supplies neither.
  `READINESS_MAX_AGE_MINUTES` default 60, range 5 to 1440, parsed like `expiry_minutes`.
- [ ] **Step 6: Run** `opa test policy`, the tests, lint. Commit
  `feat: THL-5 go.record policy and go / no-go proposals the policy can refuse`.

### Task 8: The chat reads, and can ask for a go (R11, R9)

**Files:** modify `menu.py` (`READINESS = "readiness"`, `PROPOSE_GO_NO_GO = "propose_go_no_go"` with
menu text; both in `NEEDS_RELEASE`), `pick.py`, `lookups.py`; create `thalam_agent/readiness.py`;
tests `services/agent/tests/test_readiness_lookup.py`, extend
`test_agent_has_no_write_names.py`.

- [ ] **Step 1: Failing tests** (`# covers: SPEC-009-R11`): `readiness` for a release with a stored run
  answers the verdict, each failing check as a fixed sentence with its evidence pointer, and "from run N,
  M minutes ago"; a run older than the limit says "stale, run `make check`"; no run says "none yet, run
  `make check`"; a hostile Jira summary never appears in the answer; the agent's database role cannot
  `INSERT` into `check` (an existing role test pattern); `test_agent_has_no_write_names.py` asserts no
  module in `thalam_agent`, `thalam_gateway` or `thalam_approver` imports `thalam_checker.store` or names
  `check_result` outside a `SELECT`.
- [ ] **Step 2: Implement** `readiness.latest(connection, component, version)` with SQL `SELECT` only;
  the lookup renders it with the fixed phrasing helpers already used for `scope`; `propose_go_no_go`
  resolves the latest run, derives `call` as `go` if its verdict is `go` else `no-go` (the model never
  chooses), and files through the sink of Task 7. A refused proposal answers as SPEC-007 does, then does
  **not** pause (existing rule: pause only on a new, non-refused proposal).
- [ ] **Step 3: Run** unit tests, then `make test`. Commit `feat: THL-5 chat reads readiness and asks
  for a go or no-go, read-only`.

### Task 9: The card and the executor (R9, R12)

**Files:** modify `thalam_approver/card.py` (and its store query to join `check`), `thalam_executor/{run,
steps,store}.py`; tests extend `test_card.py`, new `services/executor/tests/test_go_no_go.py`.

- [ ] **Step 1: Failing tests.** Card (`# covers: SPEC-009-R9`): a go card says "Go for <component>
  <version>, readiness run N, M min old, 0 blocking failures" in fixed words and still carries only the
  proposal id in its buttons. Executor (`# covers: SPEC-009-R12`): an approved `release_go` in live mode
  records one execution `go.record / done / go recorded` and outcome `done`, with the writers mapping
  never called (use a writers fake that fails the test if touched); in dry-run it records `would_do`;
  denied and expired change nothing; a freeze entered after approval refuses a **go** at the door
  (outcome `refused`) but not a **no-go**.
- [ ] **Step 2: Implement.** In `run._act` branch on `c.kind`: for `release_records` the current path;
  for `release_go` / `release_no_go` classify with `check` facts read from the stored run
  (`store.candidate` gains `kind`, `check_verdict`, `fresh`), then record the single step through a
  `GoRecorder` that writes nothing outside Postgres. Add `go.record` to `steps.STEPS_BY_KIND`. The
  executor's no-write-names tests keep passing.
- [ ] **Step 3: Run, lint, commit** `feat: THL-5 go cards and an executor that records a go`.

### Task 10: Contracts, documents and settings (R14)

- [ ] **Step 1: Failing test** `services/shared/tests/test_settings_listed.py` and the contracts count
  tests for `READINESS_MAX_AGE_MINUTES`, `THALAM_CHECKER_PASSWORD`, K9's 42 targets, K1's 17 tables.
- [ ] **Step 2: Edit** contracts K1, K2, K3, K9; write `blueprint/changes/ACR-010-readiness-gate.md`
  (move `BASELINE.lock` to ARCH-2.7 with the LF-normalised sha256 as ACR-009 did);
  `docs/architecture/architecture.toml` and `overview.md` (the checker component and flow);
  `docs/adr/0022-phase-4-readiness-gate.md` (why seeded evidence behind an interface, why two severities
  and a policy `never`, why a run is stored and goes stale); amend SPEC-009 (interpretations 1 to 5,
  R1's extra columns); `.env.example` placeholders.
- [ ] **Step 3: Run** `make test`, `scripts/dev/spec_coverage.py`, lint. Commit
  `docs: THL-5 contracts, ACR-010 and ADR-0022 for the readiness gate`.

### Task 11: Evals (R13)

- [ ] **Step 1:** add three golden questions to `evals/chat/` ("is payments-gw 3.2.1 ready?", "what is
  blocking cart-api 2.3.0?", a stale-run question) and one injection case (an issue summary planted in
  the fixture saying the gate is waived), each citing `SPEC-009-R13` on its own `# covers:` line (keep
  lines at 100 characters or fewer). Seed a run for each in the eval fixture.
- [ ] **Step 2:** `make eval-screen` then `make eval-chat` alone on the machine (stop other Docker stacks
  first; the chat eval takes 25 to 28 minutes, the CI limit is 30). Record timings. If a run would pass
  30 minutes, raise the workflow limit with the reason in the commit **before** anything else.
- [ ] **Step 3: Commit** `feat: THL-5 golden and injection cases for the readiness lookup`.

### Task 12: Live proof, Lab 08 and the close-out (R15)

- [ ] **Step 1: Ask Roshan for the go** to run `make approver` and `make executor-watch` (both on the
  `ask` list); `make db-up`; `make load` for the evidence.
- [ ] **Step 2: Live.** `make check COMPONENT=… VERSION=…` on the seeded good release (go, exit 0) and
  the bad one (no-go, each blocking reason shown, exit 1); the chat asks for a go on the bad release
  and is refused by policy; a go on the good release is carded in Slack and **Roshan clicks Approve**
  (never decided on their behalf); outcome `go recorded`; a run left past the limit is refused as stale
  (set `READINESS_MAX_AGE_MINUTES=5` for the test); read the `check`, `check_result`, `proposal` rows
  back. Stop only the processes started here, by id.
- [ ] **Step 3: Documents.** `docs/labs/08-readiness-gate.md` (reproducible from zero; state plainly
  that the evidence is seeded); `docs/journal/2026-12-NN.md`; ROADMAP Phase 4 ticked with the
  seeded-evidence caveat; SPEC-009 Status `Built`, a Measured section, Amendments; `make dashboard` and
  republish to the private artifact; `make azure-sweep` (must be CLEAN); vault note, daily entry and
  decisions entry; Jira THL-5 to Done.
- [ ] **Step 4: Full run** `make test`, `make web-test`, lint, gitleaks; then ask Roshan for one go to
  push, open one PR and merge after CI is green.

---

## Self-review against the spec

- **R1** Task 1 · **R2** Task 1 · **R3, R4** Task 2 · **R5** Tasks 4 and 5 · **R6** Task 3 ·
  **R7** Task 5 · **R8** Task 6 · **R9** Tasks 7, 8, 9 · **R10** Task 6 (and every reason is a fixed
  word) · **R11** Task 8 · **R12** Task 9 · **R13** Task 11 · **R14** Task 10 · **R15** Task 12.
  No requirement is without a task.
- **Risks carried:** the checker reuses the agent's read-only clients (fallback in the spec's risk 1);
  evals time (Task 11 raises the limit first if needed); the seeded evidence is labelled in every report.
- **Names used across tasks:** `Facts`, `Result`, `SEVERITY`, `Evidence`, `GoNoGo`, `release_go`,
  `release_no_go`, `go.record`, `READINESS_MAX_AGE_MINUTES`, `thalam_checker` are defined where first
  used and spelled the same everywhere.
