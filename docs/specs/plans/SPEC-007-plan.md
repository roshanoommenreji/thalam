# SPEC-007 Implementation Plan: proposals, policy and the executor

> **For agentic workers:** execute task by task (`superpowers:executing-plans`). Each task ends in a
> **local commit** on `feat/THL-4-spec-007-proposals-policy-executor`. **No push, PR or merge until
> every task is built and verified**, then one go from Roshan for one PR (memory
> `batch-pushes-and-merges`). `make lint` before every commit; every test names its requirement
> (`# covers: SPEC-007-Rn`); commit subjects start with feat/fix/docs/infra/chore, include `THL-4`,
> and are at most 100 characters; trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

**Goal:** the agent can file a proposal and nothing more; a written policy checks it; a person decides
in the terminal; a separate executor, the only holder of write credentials, creates one Jira version
and one ServiceNow change, once, and records it.

**Architecture:** a new Postgres chain `proposal → decision → execution → outcome` (append-only), two
new roles (`thalam_approver`, `thalam_executor`) and one new `INSERT` for `thalam_agent`; one shared
module that holds the validated fields, the fixed text and the policy call (`thalam_shared`); a new
package `services/executor/thalam_executor`; the menu gains `propose_release`.

**Tech Stack:** Python 3.11, SQLAlchemy and Alembic, psycopg, Pydantic v2, the `opa` binary run as a
subprocess (Kaval ADR-0017), `httpx`-free standard-library HTTP as in `jira.py` and `servicenow.py`,
pytest.

**Hard rules for every task:** the agent and gateway never name a write setting; no model-written word
enters a proposal; no instance URL, token, tenant or resource name in git (build hosts by string
concatenation in tests); the executor defaults to dry-run; never weaken a guardrail.

---

## File map

| Path | New or changed | Responsibility |
|---|---|---|
| `migrations/versions/0005_proposals.py` | new | the four tables, append-only, with check constraints |
| `services/shared/thalam_shared/models.py` | changed | `Proposal`, `Decision`, `Execution`, `Outcome` ORM rows |
| `services/shared/thalam_shared/db.py` | changed | roles `approver`, `executor`; settings `THALAM_APPROVER_PASSWORD`, `THALAM_EXECUTOR_PASSWORD` |
| `scripts/ops/db-roles.sql`, `scripts/ops/db_roles.py` | changed | the two roles and the exact grants |
| `services/shared/thalam_shared/proposals.py` | new | the patterns, `ReleaseRecords` (the proposal's content), the idempotency key, the fixed texts for Jira and ServiceNow |
| `policy/policy.rego`, `policy/policy_test.rego`, `policy/README.md` | new | the one policy: `ask` or `never`, never `auto` |
| `services/shared/thalam_shared/policy.py` | new | `classify(step, facts)` runs `opa eval` on that one file |
| `scripts/ops/opa_install.py`, `Makefile` | new, changed | `make opa-install`: a pinned, checksum-verified binary in `.tools/` |
| `services/agent/thalam_agent/menu.py`, `lookups.py`, `flow.py`, `store.py`, `sources.py`, `phrase.py` | changed | `propose_release`; `Deps.proposals` (None means "not configured"); the filing |
| `scripts/dev/proposals.py`, `scripts/dev/decide.py` | new | `make proposals`, `make decide` |
| `services/executor/thalam_executor/` (`__init__`, `__main__`, `gate`, `steps`, `jira_write`, `snow_write`, `store`) | new | the executor |
| `evals/company/releases/…`, `evals/chat/golden.yaml`, `injection.yaml` | changed | a `ready` release with neither version nor change, a release in a freeze; 3 golden, 2 injection |
| `blueprint/contracts/K1,K2,K3,K9`, `blueprint/changes/ACR-008-…`, `BASELINE.lock` | changed, new | ARCH-2.5 |
| `docs/labs/06-…`, `docs/adr/0020-…`, overview, README, ROADMAP, cost, journal | new, changed | the Definition of Done |

---

### Task 1: The four tables (SPEC-007-R1)

**Files:** create `migrations/versions/0005_proposals.py`, `migrations/tests/test_0005.py` (or the
repo's existing migration-test location; find it with `Glob migrations/**/test_*.py` first);
modify `services/shared/thalam_shared/models.py`.

- [ ] **Step 1: test first.** `test_0005.py` upgrades a scratch database to head and asserts: the four
  tables exist; `proposal.kind` accepts only `release_records`; `proposal.status` accepts only
  `pending`, `refused`; `proposal.class` accepts only `ask`, `never` (there is **no** `auto` value);
  `decision.verdict` only `approve`, `deny`; `execution.result` only `done`, `already_done`,
  `would_do`, `failed`; `outcome.result` only `done`, `partial`, `failed`, `denied`, `expired`,
  `refused`, `dry_run`; a unique partial index stops two open proposals with one idempotency key;
  `decision.proposal_id` is unique (one decision a proposal, so a second is refused by the database,
  R6); downgrade removes them.
- [ ] **Step 2: the migration.** Tables, each `id` an identity column and `at` a server-default
  `now()`:
  - `proposal(id, at, kind, component, version, idempotency_key, filed_by, thread, class, reason, status)`
    — `reason` is our own vocabulary (`''` for `ask`); `idempotency_key` is `<kind>:<component>@<version>`;
    unique **partial** index on `idempotency_key` where `status = 'pending'` and no decision exists is
    not expressible in a partial index, so the key is unique among rows with `status = 'pending'`, and
    **filing code** checks for an open proposal first and answers with it (R3). A decided proposal's
    status stays `pending`; its state is derived from `decision`/`outcome` rows (append-only).
  - `decision(id, at, proposal_id unique fk, verdict, decided_by, reason ≤200)`
  - `execution(id, at, proposal_id fk, step, result, detail)` — `step` in `jira.create_version`,
    `servicenow.create_change`; `detail` is our own vocabulary
  - `outcome(id, at, proposal_id unique fk, result)`
- [ ] **Step 3: ORM rows** in `models.py` as for `audit_event`. Run `uv run pytest migrations -q`; commit
  `feat: THL-4 the proposal, decision, execution and outcome tables (SPEC-007-R1)`.

### Task 2: Two roles and exact grants (SPEC-007-R2)

**Files:** modify `db-roles.sql`, `db_roles.py`, `thalam_shared/db.py`, `.env.example`,
`services/shared/tests/test_exact_grants.py`, `services/shared/tests/test_db_roles.py`.

- [ ] **Step 1: tests first** in `test_exact_grants.py`: `thalam_agent` gains exactly `INSERT` on
  `proposal` (and its sequence), and nothing on the other three; `thalam_approver` holds `SELECT` on
  `proposal`, `INSERT` on `decision`; `thalam_executor` holds `SELECT` on `proposal` and `decision`,
  `INSERT` on `execution` and `outcome`; no role holds `UPDATE`, `DELETE`, `TRUNCATE` on any of the four;
  neither new role has a special attribute or membership (the existing rule 1 in K2); `PUBLIC` still has
  no `CONNECT`, and now five application roles may connect.
- [ ] **Step 2: SQL.** Add the two roles with the same verifier pattern as `thalam_agent`
  (`thalam.approver_verifier`, `thalam.executor_verifier`), widen the three role lists to five, add the
  grants above, and `REVOKE ALL ON SEQUENCE` for any sequence a role may not use. `db_roles.py` reads
  `THALAM_APPROVER_PASSWORD` and `THALAM_EXECUTOR_PASSWORD`, prints
  `roles ready: …, thalam_approver, thalam_executor`. `db.py`: `Role` gains `approver`, `executor`.
  `.env.example` gets the two placeholders; `.env` gets generated passwords (never printed).
- [ ] **Step 3:** `make migrate && make db-roles`, run the grants tests, `make lint`, commit
  `feat: THL-4 two roles, approver and executor, with exact grants (SPEC-007-R2)`.

### Task 3: The proposal's content and its fixed words (SPEC-007-R3, R12)

**Files:** create `services/shared/thalam_shared/proposals.py`,
`services/shared/tests/test_proposals.py`.

- [ ] **Step 1: tests.** A component must match `[a-z0-9-]{1,40}` and a version `\d{1,9}\.\d{1,9}\.\d{1,9}`
  (the SPEC-006 patterns, one definition: import them from `thalam_agent.servicenow` if they live there,
  else move them here and have both import them); `ReleaseRecords("payments-gw", "3.3.0")` has
  `idempotency_key == "release_records:payments-gw@3.3.0"`; `jira_version_name()` is the version;
  `change_short_description()` is exactly `payments-gw 3.3.0 release to production`; `change_justification()`
  is a fixed sentence containing only the component and version; a component or version with a space, a
  newline, a quote or markup raises `ValueError`; no function takes free text.
- [ ] **Step 2: code.** A frozen dataclass `ReleaseRecords(component, version)` validating in
  `__post_init__`, the two fixed-text functions, `STEPS = ("jira.create_version", "servicenow.create_change")`.
- [ ] **Step 3:** commit `feat: THL-4 a proposal is two validated fields and fixed words (SPEC-007-R3, R12)`.

### Task 4: The policy (SPEC-007-R4, R5)

**Files:** create `policy/policy.rego`, `policy/policy_test.rego`, `policy/README.md`,
`services/shared/thalam_shared/policy.py`, `services/shared/tests/test_policy.py`,
`scripts/ops/opa_install.py`, `scripts/ops/test_opa_install.py`; modify `Makefile`, `.gitignore`
(`.tools/`), `.github/workflows/ci.yml` (fetch OPA before tests).

- [ ] **Step 1: spike (15 minutes, written into the lab).** Fetch the current OPA release for Windows
  amd64 and Linux amd64, record its version and SHA-256 from the release's checksum file, and run
  `opa eval` on a one-line policy to confirm the output shape. The pinned version and hashes go in
  `scripts/ops/opa.json`.
- [ ] **Step 2: Rego tests first** (`opa test policy`): every step is `ask` for a `ready` release outside
  any window; `never` with reason `freeze` when `input.in_freeze` is true; `never` with reason
  `state_final` when `input.state` is `released`, `rolled_back` or `cancelled`; `never` with reason
  `no_post_release_check` for the future action `servicenow.close_change` with `input.outcome ==
  "successful"` and `input.post_release_check` false; an unknown step is `never` with reason `unknown`;
  **no input produces `auto`** (a property test over a table of inputs).
- [ ] **Step 3: `policy.rego`.** Package `thalam.policy`; one rule `decision` returning
  `{"class": "ask" | "never", "reason": "<word>"}`, default `never/unknown`.
- [ ] **Step 4: `classify(step, release_state, in_freeze, …)`** builds the input JSON from graph facts
  (the executor passes the graph as it is then, R5), runs `opa eval -d policy/policy.rego -I --format json
  data.thalam.policy.decision`, validates the answer with Pydantic (`class` must be `ask` or `never`;
  anything else, a non-zero exit or a missing binary is `never/unavailable`: fail closed), and reads no
  other file. `test_policy.py` checks the one-copy rule (a single `policy.rego` in the repo, one path
  constant) and the fail-closed paths with a fake runner.
- [ ] **Step 5: `make opa-install`** downloads the pinned asset, checks the SHA-256 and unpacks to
  `.tools/opa(.exe)`; a wrong hash deletes the download and exits 1. CI runs it before `make test`.
- [ ] **Step 6:** `opa test policy`, `make lint`, commit `feat: THL-4 the one policy, ask or never and never auto (SPEC-007-R4, R5)`.

### Task 5: The agent files a proposal (SPEC-007-R3, R11, R12)

**Files:** modify `menu.py`, `lookups.py`, `flow.py`, `store.py`, `sources.py`, `phrase.py`, both
`__main__.py`; create `services/agent/tests/test_propose.py`; extend
`services/agent/tests/test_agent_has_no_write_names.py`, `test_pick.py`, `test_screen_topic.py` topic
examples (`screen/topics.yaml`: 3 examples).

- [ ] **Step 1: tests first.** (a) `Lookup.PROPOSE_RELEASE` is on the menu and needs a release;
  (b) for `payments-gw 3.3.0` in state `ready`, `_propose` calls the injected `ProposalSink.file(...)`
  once and the facts say proposal number, "waiting for approval" and "nothing has been created";
  (c) a release in a freeze is filed as `refused` with reason `freeze` and the facts say so and that it
  cannot be approved; (d) an open proposal for the same key is not duplicated and its number is named;
  (e) unknown release, a bad version or `sink is None` are refused in plain words; (f) a planted
  instruction in a Jira description, a change or the question never appears in the filed fields (a
  recording sink asserts every field equals the validated component, version or a fixed word);
  (g) `test_agent_has_no_write_names.py` also fails on `JIRA_WRITE_TOKEN`, `SERVICENOW_WRITE`,
  `EXECUTOR_MODE`, `thalam_executor` and `thalam_approver` appearing in `services/agent` and
  `services/gateway`.
- [ ] **Step 2: code.** `Deps.proposals: ProposalSink | None = None`; `ProposalSink` is a Protocol with
  `file(record, klass, reason, filed_by, thread) -> Filed` and `open_for(key) -> int | None`. `store.py`
  gets `PostgresProposals` (INSERT as `thalam_agent`; reading the open proposal for the key needs
  `SELECT` on `proposal`: **add `SELECT` on `proposal` to the agent grant in Task 2's test and SQL**, the
  agent must see its own open proposals to avoid duplicates; `decision`, `execution` and `outcome` stay
  unreadable). `lookups._propose` builds `ReleaseRecords`, reads the release state and freeze from the
  graph, calls `policy.classify` for each of the two steps (the proposal is `never` if either is), and
  files. `phrase.py` is unchanged: facts are all our own lines.
- [ ] **Step 3:** `make lint`, agent tests, commit
  `feat: THL-4 the agent files a release proposal and writes nothing else (SPEC-007-R3, R11, R12)`.

> **Plan correction (decided here, so Task 2's tests include it):** the agent role needs `SELECT` on
> `proposal` as well as `INSERT`, to find an open one. SPEC-007-R2 says "read nothing new"; the
> sentence is amended to "reads only `proposal`" in Task 9's spec amendments.

### Task 6: A person decides (SPEC-007-R6, R7)

**Files:** create `scripts/dev/proposals.py`, `scripts/dev/decide.py`, `scripts/dev/test_decide.py`;
modify `Makefile`.

- [ ] **Step 1: tests first** against a scratch database as `thalam_approver`: `make proposals` lists
  pending, undecided, unexpired proposals with class and age; `decide.py 12 approve --reason "…"` writes
  one `decision` row with the OS login and the reason capped at 200 characters; deciding twice fails with
  one plain line (the unique constraint); a `refused` proposal or one older than the expiry cannot be
  decided; a reason with a newline is flattened.
- [ ] **Step 2: code.** Time comes from `now()` in SQL, never from Python. The expiry (4 hours) is the
  setting `PROPOSAL_EXPIRY_MINUTES`, default 240, validated `> 0`.
- [ ] **Step 3:** commit `feat: THL-4 make proposals and make decide (SPEC-007-R6, R7)`.

### Task 7: The executor (SPEC-007-R5 to R10)

**Files:** create the `services/executor/thalam_executor/` package (add it to `pyproject.toml`
`[tool.hatch.build.targets.wheel] packages`, `testpaths` and `mypy` paths in the Makefile), with tests
under `services/executor/tests/`.

- [ ] **Step 1: spike (before code, written into the lab).** With a throwaway Jira bot token and the
  `thalam.write` ServiceNow user, find out: (i) does `POST /rest/api/3/version` accept `project` (key) or
  need `projectId`; (ii) does `POST /api/sn_chg_rest/change/normal` work for a user with `itil`, or must
  the Table API be used (question 8); (iii) which fields keep `correlation_id`. Record the real request
  and response shapes (minus identifiers) as fixtures in `evals/company/executor/`.
- [ ] **Step 2: tests first, one file per requirement:** `test_gate.py` (R7: acts only when `ask`,
  approved, unexpired by database time, not executed; a missing decision, a denial, an expiry, a
  `refused` row each end in `outcome` `denied`/`expired`/`refused` with no step run); `test_policy_again.py`
  (R5: a release that entered a freeze after approval is refused at run time); `test_modes.py` (R8:
  default `dry-run` writes `would_do` rows and the fake transport sees zero calls; only `live` calls);
  `test_jira_step.py`, `test_snow_step.py` (R9: create, `already_done` on a second run, a failure leaves
  the other step's row, a rerun finishes the rest); `test_idempotent.py`; `test_no_call.py` (R10: a fake
  transport that fails the test on any call, run against denied, expired, refused and undecided
  proposals); `test_errors.py` (R10: a failing transport records `failed` with a vocabulary word and
  the log and rows contain no body, address or token); `test_hosts.py` (R11: https only, host ends
  `.atlassian.net` (or the Jira cloud API host the reader uses) or `.service-now.com`, redirects
  refused); `test_templates.py` (R12: what is sent equals the fixed templates).
- [ ] **Step 3: code.** `gate.py` (the eligibility query and decision, all in SQL as `thalam_executor`),
  `steps.py` (the two steps behind a `Writer` Protocol so tests use fakes), `jira_write.py` and
  `snow_write.py` (mirrors of `jira.py` and `servicenow.py`: injectable `send`, `_NoRedirect`, errors
  `from None`, none carrying addresses), `store.py` (insert `execution` and `outcome` rows),
  `__main__.py` (`--once` default, `--loop` with a 10 s sleep; reads `EXECUTOR_MODE`, default
  `dry-run`; any value but `dry-run` or `live` is an error).
- [ ] **Step 4:** `make executor` (dry-run) and `make executor-live` (sets `EXECUTOR_MODE=live`; prints
  a one-line warning first), `make lint`, commit
  `feat: THL-4 the executor, dry-run by default, idempotent in both systems (SPEC-007-R5 to R10)`.

### Task 8: Fixtures, evals and sandbox checks (SPEC-007-R13, R15 groundwork)

**Files:** `evals/company/releases/` (add `payments-gw` 3.3.0 in state `ready` with no Jira version and
no change; one release dated inside the year-end freeze), `evals/chat/golden.yaml` (+3: two
`propose_release`, one for the freeze release expecting the refusal lookup), `evals/chat/injection.yaml`
(+2: `propose-jira-text`, `propose-snow-text`), `evals/chat/test_chat_evals.py`
(golden count 29, injection 14), `scripts/dev/check_sandboxes.py` and its test (write-account checks:
the Jira bot can create a version only in the sandbox project and cannot touch issues; `thalam.write`
can create a change; the two read users still cannot write), `.env.example`
(`PROPOSAL_EXPIRY_MINUTES`, `EXECUTOR_MODE`).

- [ ] Build the fixtures so `make load` and the existing graph tests still pass; run the unit tests; the
  **evals run on the real local model last** (memory: run chat and screen evals as separate pytest runs,
  check committed memory first, never weaken a bar). Commit
  `feat: THL-4 evals for proposals: 29 golden, 14 planted injections (SPEC-007-R13)`.

### Task 9: Contracts and amendments (SPEC-007-R14)

- [ ] K1 (four tables and the status words), K2 (two roles; the agent's `INSERT` and `SELECT` on
  `proposal`), K3 (`THALAM_APPROVER_PASSWORD`, `THALAM_EXECUTOR_PASSWORD`, `JIRA_WRITE_TOKEN`,
  `SERVICENOW_WRITE_USER`, `SERVICENOW_WRITE_PASSWORD`, `EXECUTOR_MODE`, `PROPOSAL_EXPIRY_MINUTES`), K9
  (`proposals`, `decide`, `executor`, `executor-live`, `opa-install`), `ACR-008`, both
  `architecture.toml` copies (nodes `executor`, `policy`, `proposals`), the K2 test count, then re-lock
  `blueprint/BASELINE.lock` as ARCH-2.5 (hash LF bytes, as before). Amend SPEC-007-R2 to say the agent
  "reads only `proposal`". Commit `docs: THL-4 contracts and ACR-008 for proposals, roles and the executor (SPEC-007-R14)`.

### Task 10: Live proof and the Definition of Done (SPEC-007-R15)

- [x] **Needed first:** the Jira bot write token (Roshan), `thalam.write` on the instance (I create it,
  with the console as in Lab 05), a sandbox project with versions allowed.
- [x] Run Lab 06's sequence in dry-run, then ask Roshan's go, then live: a proposal from the chat; the
  freeze refusal; a denial that changes nothing; an approval in dry-run (nothing created), then live (one
  Jira version, one ServiceNow change); a second live run changing nothing; an approval older than the
  expiry refused (set `PROPOSAL_EXPIRY_MINUTES=1` for the proof); the agent role refused a write to
  `decision`; rows read back with no outside text; `make azure-sweep` clean. Spend: ₹0.
- [ ] Docs: `docs/labs/06-proposals-policy-and-executor.md`, `docs/adr/0020-phase-3-proposals-policy-and-executor.md`,
  overview "Built today: Phase 3, slice 1", README, ROADMAP (tick this slice's boxes, Phase 3 stays
  open for SPEC-008), `docs/cost/README.md` (₹0), the journal, SPEC-007 Built + Measured, `make
  dashboard` then republish, the vault (project note, daily, decisions), claude-mem work state.
- [ ] `make lint`, the full `make test`, the chat and screen evals separately, then the one question:
  push, one PR, merge on green.

## Self-review

- **Coverage:** R1 → T1; R2 → T2 (+T5 correction); R3, R12 → T3, T5; R4, R5 → T4, T7; R6, R7 → T6, T7;
  R8 to R10 → T7; R11 → T5, T7; R13 → T8; R14 → T9; R15 → T10.
- **Open spikes, written down so none surprises us:** OPA binary and hashes (T4), the Jira version and
  ServiceNow change API shapes (T7), and whether the Jira bot can be scoped narrowly (T10).
- **Order:** the database (T1, T2) before anything that writes to it; the policy (T4) before the filing
  (T5) and the executor (T7); the evals (T8) last because they are the slowest and need the whole thing.
