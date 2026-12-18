# SPEC-011 Implementation Plan: the post-release watch

> **For agentic workers:** execute task by task (`superpowers:executing-plans`). Each task ends in a
> **local commit** on `feat/THL-7-spec-011-post-release-watch`. **No push, PR or merge until every
> task is built and verified**, then one go from Roshan for one PR. `make lint` before every commit,
> gated on its exit code; every test names its requirement (`# covers: SPEC-011-Rn`); commit subjects
> start with feat/fix/docs/infra/chore, include `THL-7`, are at most 100 characters, and end with the
> session's trailers. Test first: write the failing test, see it fail, then write the code. Read a
> file before editing it; names are the contract.

**Goal:** `make deploy` and `make watch` turn a shipped release into a verdict and a proposal; a
person approves in Slack; the executor releases the Jira version and closes the ServiceNow change.

**Architecture:** migration `0009` (`deployment`, `watch_run`, `watch_signal`; `release_event.source`;
`proposal.watch_run_id`); a package `services/watcher/thalam_watcher` shaped like `thalam_checker`;
role `thalam_watcher`; three executor steps; Prometheus and a fake service for signals.

**Tech Stack:** Python 3.11 standard library for the fake service and the Prometheus client,
SQLAlchemy, Alembic, OPA, Docker Compose.

**Hard rules:** the agent stays read-only; only the executor writes to Jira and ServiceNow; the
watcher names no write setting; no metric label or external text reaches a stored line; time is the
database's `now()`; no URL, ID or token in git; the only guardrail change is the freeze exemption
Roshan approved (SPEC-011 question 8).

**Interpretations made while planning (amend the spec in Task 9):**
1. **The loader must tell its own history from the runtime's.** `release_event.source` is `files`
   (default) or `runtime`. `make load` compares only `files` events, so a deploy does not make the
   next load fail.
2. **`make deploy` runs as `thalam_loader`** (it stands in for CD, as `seed-evidence` stands in for a
   pipeline). The watcher role cannot change a release's state.
3. **Proposal kinds** `release_close` (healthy) and `release_close_issues` (degraded), filed through
   `thalam_agent.proposals.PostgresProposals` with the watcher's transaction.
4. **Steps:** healthy = `jira.release_version`, `servicenow.close_change`; degraded =
   `rollback.recommend` (recorded only), `servicenow.close_change`.
5. **The degraded live proof needs a second release in `change_approved`.** Task 9 appends the
   missing events to `promo-svc` 1.3.0 in the fixtures, after checking no eval answer depends on it.

---

**Correction at Task 9:** no fixture release was in `change_approved`, and `promo-svc` 1.3.0 is
`cancelled`. `change_approved` was added to `payments-gw` 3.3.0 (the healthy proof) and, with `ready`, to
`pricing-svc` 1.8.0 (the degraded one) instead. `payments-gw` 3.2.1 stays `ready`: it is the fixture's
"approved in ServiceNow but not recorded here" case.

## File map

| Path | New or changed | Responsibility |
|---|---|---|
| `migrations/versions/0009_post_release_watch.py` | new | tables, columns, constraints |
| `services/shared/thalam_shared/{models,db,proposals,outcomes,policy}.py` | changed | records, role, words, policy input |
| `scripts/ops/db-roles.sql`, `db_roles.py`, `ci.yml`, `.env.example` | changed | role `thalam_watcher` |
| `services/collector/thalam_collector/load.py` | changed | compare `files` events only |
| `scripts/dev/fake_service.py`, `deploy/prometheus.yml`, `compose.yaml` | new / changed | the signals |
| `services/watcher/thalam_watcher/` (`signals`, `verdict`, `store`, `run`, `deploy`, `__main__`) | new | the watch |
| `policy/policy.rego`, `policy_test.rego` | changed | close rules, freeze exemption |
| `services/executor/thalam_executor/{jira_write,snow_write,run,store,__main__}.py` | changed | the writes |
| `services/approver/thalam_approver/{card,store,loop}.py` | changed | the close card |
| `services/agent/thalam_agent/{menu,pick,lookups}.py`, `watch.py` | changed / new | `watch` lookup |

---

### Task 1: Spikes against the sandboxes (needs Roshan's go: it writes)

- [ ] **Step 1:** Roshan creates a new Jira write token (the current one ends 2026-12-21); update
  `.env`; `make sandboxes`.
- [ ] **Step 2: ServiceNow.** With a scratch script in the session scratchpad and the write user:
  create one change with `correlation_id` `spike@0.0.0`, then PATCH `state` step by step towards
  `-1` (Implement), `0` (Review), `3` (Closed) with `close_code` `successful` and fixed
  `close_notes`. Record which calls succeed, by status code only.
- [ ] **Step 3: Jira.** Create version `spike 0.0.0` in the sandbox project and `PUT
  /rest/api/3/version/{id}` with `{"released": true, "releaseDate": ...}`. Record the status code.
  Delete the version afterwards if the account may.
- [ ] **Step 4:** Write the findings into SPEC-011 under "Numbers". If the write user cannot reach
  Closed, take the fallback: the close step succeeds only from Implement (`-1`) or Review (`0`), and
  says `rejected` otherwise. Commit `docs: THL-7 record the close spikes`.

Tasks 2 to 5 need neither the token nor the go, so they can run while waiting.

### Task 2: Tables, role and the loader (R6, R12)

**Files:** migration `0009`, `models.py`, `db.py`, `db-roles.sql`, `db_roles.py`, `ci.yml`,
`.env.example`, `services/conftest.py`, `load.py`; tests `services/shared/tests/test_watch_schema.py`,
`test_exact_grants.py`, `services/collector/tests/test_load_runtime_events.py`.

- [ ] **Step 1: Failing tests.** Tables: `deployment(id, at, release_id fk, deployed_by)`;
  `watch_run(id, at, deployment_id fk, verdict IN ('healthy','degraded','unknown'),
  window_minutes 2..1440)`; `watch_signal(id, watch_run_id fk, name IN ('errors','latency',
  'traffic','saturation'), baseline double null, observed double null, result IN
  ('pass','fail','unknown'), UNIQUE(watch_run_id, name))`; append-only for every role.
  `proposal.watch_run_id` is set exactly for the two close kinds; `check_run_id` is set exactly for
  the two go kinds. `execution.step` accepts the three new steps. Grants: watcher SELECT
  `component, release, release_event, deployment, proposal`, INSERT `watch_run, watch_signal,
  proposal`; loader INSERT `deployment`; executor SELECT `watch_run` and INSERT `release_event`;
  approver SELECT `watch_run, watch_signal`; agent SELECT on the three. Load test: after a `runtime`
  event is inserted, `load()` of the same files succeeds and adds nothing.
- [ ] **Step 2:** Run, expect failure.
- [ ] **Step 3:** Migration in `0007`'s style (`op.f` names; `downgrade()` reverses), models to
  match, role in the same five places as `thalam_noter`, `source` column
  `TEXT NOT NULL DEFAULT 'files' CHECK IN ('files','runtime')`, and in `load.py` select stored events
  `WHERE source = 'files'`. Events written at runtime use `clock_timestamp()`, because
  `(release_id, at)` is unique and two share a transaction.
- [ ] **Step 4:** Schema, grants, round-trip, `make db-roles`, `make lint`. Commit
  `feat: THL-7 watch tables, watcher role and runtime release events`.

### Task 3: Signals to measure (R1)

**Files:** `scripts/dev/fake_service.py`, `scripts/dev/test_fake_service.py`,
`deploy/prometheus.yml`, `compose.yaml`, `scripts/dev/test_compose.py`.

- [ ] **Step 1: Failing tests** (`R1`): `metrics(elapsed, degraded)` returns, per component,
  `http_requests_total`, `http_errors_total` (counters that only grow),
  `request_latency_p95_seconds` and `saturation_ratio`; degraded raises errors to 12 %, latency to
  2.5 times, saturation to 0.95. In `test_compose.py`: replace "postgres is the only service" with
  "postgres is the only service without a profile"; `prometheus` is pinned by digest, has profile
  `watch`, binds `127.0.0.1:9090:9090`.
- [ ] **Step 2:** Run, expect failure.
- [ ] **Step 3:** `http.server` on `127.0.0.1:9100`: `GET /metrics`, `POST /degrade`,
  `POST /recover` (loopback only). Prometheus scrapes `host.docker.internal:9100` every 5 s,
  `--storage.tsdb.retention.time=1d`. If the container cannot reach a loopback-bound host process,
  bind the fake service to the Docker host interface only, never `0.0.0.0`, and say so in the lab.
- [ ] **Step 4:** Run it once by hand and query `saturation_ratio`. Commit
  `feat: THL-7 a fake service and Prometheus behind the watch profile`.

### Task 4: Queries and the verdict (R3, R4, R5)

**Files:** `thalam_watcher/{__init__,signals,verdict}.py`; tests `test_signals.py`,
`test_verdict.py`.

```python
@dataclass(frozen=True)
class Period:
    errors: float | None       # error ratio 0..1
    latency: float | None      # p95 seconds, averaged
    traffic: float | None      # requests per second
    saturation: float | None   # 0..1
    samples: int
    expected: int

def judge(baseline: Period, observed: Period) -> tuple[str, tuple[Signal, ...]]
# unknown: any value None or samples < 0.8 * expected in either period
# fail: errors > 0.05 or > baseline + 0.02; latency > 1.5 * baseline;
#       traffic < 0.5 * baseline; saturation > 0.90
# verdict: unknown if any unknown, else degraded if any fail, else healthy
```

- [ ] Tests at each threshold, both sides; unreachable Prometheus, a non-`success` body, `NaN` and an
  empty result all give `None`; a component that fails `COMPONENT` raises before any request.
- [ ] `PrometheusClient(base_url)`: base must be `http://127.0.0.1` or `localhost`; instant queries
  `GET /api/v1/query?query=..&time=..` with a 10 s timeout, built only from fixed templates and the
  validated name. `time` is the end of each period. Commit `feat: THL-7 signal queries and verdict`.

### Task 5: Deploy, watch and file (R2, R6, R7)

**Files:** `thalam_watcher/{store,run,deploy,__main__}.py`, `proposals.py` (shared); tests
`test_deploy.py`, `test_run.py`.

```python
@dataclass(frozen=True)
class CloseRelease:          # in thalam_shared/proposals.py
    component: str
    version: str
    call: str                # "healthy" | "degraded"
    watch_run_id: int
    # kind: release_close | release_close_issues
    # idempotency_key: f"{kind}:{component}@{version}:watch{watch_run_id}"
    # correlation_id, jira_version_name: as ReleaseRecords
```

- [ ] `deploy(component, version)` as loader: under an advisory lock, require state
  `change_approved`, insert `deployment` and the `deploying` then `verifying` events.
- [ ] `run_watch`: latest deployment; wait until `at + window` (print the time left; Ctrl+C writes
  nothing); read both periods; `judge`; write run and signals in one transaction; `healthy` or
  `degraded` asks the policy and files; `unknown` files nothing. A second run of a finished
  deployment is a new run, but refuses to file while an open close proposal exists for the release.
- [ ] Exit codes: 0 healthy, 1 degraded, 2 bad input or setting, 3 Postgres, 4 unknown.
- [ ] A test greps `thalam_watcher` for `_WRITE_` and finds nothing. Commit
  `feat: THL-7 record a deployment, watch it and file the close`.

### Task 6: Policy (R8, R9)

**Files:** `policy/policy.rego`, `policy_test.rego`, `thalam_shared/policy.py`.

- [ ] **Failing Rego and Python tests:** input gains `"watch": {"verdict": .., "fresh": ..}`. For
  `jira.release_version`: `ask` only with a healthy, fresh watch. For `servicenow.close_change`:
  outcome `successful` needs healthy and fresh; `successful_issues` needs degraded;
  `rollback.recommend` needs degraded. New reasons `watch_not_healthy`, `watch_stale`; a missing
  `watch` on these steps is `unknown`. The three close steps are exempt from `freeze`;
  `jira.create_version`, `servicenow.create_change` and `go.record` call `go` are not. State must be
  `verifying`.
- [ ] Keep `no_post_release_check` and its tests; `post_release_check` is healthy and fresh.
- [ ] `make policy-test`. Commit `feat: THL-7 policy rules for closing a release`.

### Task 7: The executor writes (R10, R11)

**Files:** `steps.py`, `jira_write.py`, `snow_write.py`, `run.py`, `store.py`, `__main__.py`.

- [ ] **Failing tests** with a fake `send`: `JiraReleaser.ensure` finds the version by name, returns
  `already_done` if released, else `PUT` with `released: true` and today's `releaseDate`; a missing
  version is `rejected`. `SnowCloser.ensure` finds by `correlation_id`, returns `already_done` when
  state is `3`, else walks the states Task 1 proved, with `close_code` and a fixed `close_notes`.
- [ ] `store.candidates` also returns `watch_run.verdict` and freshness (database clock).
  `run.py` gets `_close()` beside `_record_go`: policy before every step; dry-run records
  `would_do`; `rollback.recommend` records `done` with detail `rollback recommended` and calls
  nothing; after a healthy `done`, insert the `released` event (`runtime`) once.
- [ ] A test kills the pass between the two steps and reruns: no second write. Commit
  `feat: THL-7 the executor releases the version and closes the change`.

### Task 8: The card and the chat (R13, R14)

**Files:** approver `card.py`, `store.py`, `loop.py`; `outcomes.py`; agent `menu.py`, `pick.py`,
`lookups.py`, new `watch.py`; `evals/chat/{golden,injection}.yaml`.

- [ ] The card shows the four signals (baseline, observed, result) as numbers, and says for a
  degraded one that rollback is for a person to do. `CLOSE_WORDS` and `ISSUES_WORDS` in
  `outcomes.py`; tests pin that no word comes from outside.
- [ ] Lookup `watch`: the latest stored run for a release, its age in words and the verdict; none
  stored says `make watch`. Menu wording stays short.
- [ ] One golden question and one injection case. `make evals` in two separate runs (memory
  `laptop-memory-and-bun-leak`). Do not raise `ALLOWED_WRONG`. Commit
  `feat: THL-7 the close card and the watch lookup`.

### Task 9: Contracts and documents

- [ ] Make targets `deploy`, `watch`, `fake-service`, `watch-up`; update `.claude/settings.json`,
  K1, K2, K3, K9 and the pinned target count; ACR-012; ADR-0024 (the watch, and the freeze
  exemption); `BASELINE.lock`; `architecture.toml` and `overview.md`; `policy/README.md`; spec proof
  table and "Amended at build".
- [ ] Fixture events for `promo-svc` 1.3.0 (`scoped`, `ready`, `change_approved`); run the golden
  set; `make load`.
- [ ] `uv run pytest services scripts`, `make policy-test`, `make web-test`, `make lint`. Commit
  `docs: THL-7 contracts, ACR-012, ADR-0024 and architecture`.

### Task 10: Live proof and close-out (R15)

Ask Roshan before `make approver` and `make executor-watch`.

- [ ] Healthy: `make watch-up fake-service`, wait one window, `make deploy` `payments-gw` 3.2.0,
  `make watch` with `WATCH_WINDOW_MINUTES=2`, approve in Slack, check the version is released and the
  change closed.
- [ ] Degraded: the same for `promo-svc` 1.3.0 with `POST /degrade` after the deploy.
- [ ] Lab 10, journal, ROADMAP ticks (DORA moves to SPEC-012), spec "Measured", vault, dashboard,
  `make azure-sweep`.

## Spec coverage

R1: T3. R2: T5. R3: T4. R4: T4. R5: T4, T5. R6: T2, T5. R7: T5. R8: T6. R9: T6. R10: T7.
R11: T7. R12: T2, T5. R13: T8. R14: T8. R15: T10.
