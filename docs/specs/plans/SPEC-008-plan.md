# SPEC-008 Implementation Plan: Slack approval, reminders and a chat that resumes

> **For agentic workers:** execute task by task (`superpowers:executing-plans`). Each task ends in a
> **local commit** on `feat/THL-4-spec-008-slack-approval`. **No push, PR or merge until every task is
> built and verified**, then one go from Roshan for one PR (memory `batch-pushes-and-merges`).
> `make lint` before every commit; every test names its requirement (`# covers: SPEC-008-Rn`); commit
> subjects start with feat/fix/docs/infra/chore, include `THL-4`, are at most 100 characters, and end
> with the trailers the session gives. Read a file before editing it; the line numbers below are
> hints, the names are the contract.

**Goal:** a person approves a proposal by clicking a Slack card; the card nags and expires on a
clock; the executor (watching) acts on the approval; the chat thread that asked pauses with
`interrupt()` and resumes with the outcome. The agent still only files, a person still decides, the
executor still alone writes.

**Architecture:** one new append-only table (`approval_notice`); a new package
`services/approver/thalam_approver` (Slack Socket Mode + Web API, DB role `thalam_approver`, no model,
no write accounts); the decision logic moves from `scripts/dev/decide.py` into
`thalam_shared.decisions` so the terminal and Slack share one code path; the chat graph gains a
`wait` node holding only the `interrupt()`; a resumer thread in the gateway (role `thalam_agent`,
reads `outcome`) resumes paused threads; `python -m thalam_executor --watch` loops live only.

**Tech Stack:** Python 3.11, LangGraph 1.3 (`interrupt`, `Command`), `slack-sdk` (sync
`SocketModeClient` and `WebClient`), SQLAlchemy and Alembic, Pydantic v2, pytest; React and vitest
for the one banner.

**Hard rules for every task:** no Slack token, channel ID, user ID, workspace name, instance URL or
tenant in git (placeholders in `.env.example`; build hosts and IDs by concatenation in tests); text
from Slack, a person, Jira or ServiceNow never enters a decision, notice or message except the Slack
user ID and the proposal number; the agent, gateway and executor never name a Slack token; the
approver never names a write setting, a model or an executor import; time is the database's `now()`;
never weaken a guardrail.

**Interpretations made while planning (amend the spec in Task 11):**
1. R3's allow-list governs **Slack clicks**. `make decide` has no Slack ID; it is governed by
   four-eyes (R4) and by holding the approver database password.
2. The identity string in `SLACK_APPROVERS` is what `proposal.filed_by` holds: for the web chat that is
   the Entra object id (`session.identity.oid`), for the terminal the OS login.
3. The chat pauses only when **this call filed a new, non-refused proposal**. A proposal already on
   file, or refused, answers as today and does not pause (a thread could never be matched to an
   outcome filed from another thread).
4. A decision made with four-eyes off by the person who filed it has the reason
   `approved in Slack; four-eyes off` (or `denied ...`), so R4 and R6's fixed reasons both hold.
5. The resumed message reaches the page through a small status banner and one gateway endpoint, not
   by appending to the assistant-ui message list.

---

## File map

| Path | New or changed | Responsibility |
|---|---|---|
| `migrations/versions/0006_approval_notice.py` | new | the table, append-only, unique `(proposal_id, kind)` |
| `services/shared/thalam_shared/models.py` | changed | `ApprovalNotice` row |
| `scripts/ops/db-roles.sql` | changed | exact grants (R2) |
| `services/shared/thalam_shared/approval.py` | new | `Approvers`, `four_eyes_on`, `Timings`, the fixed reason texts |
| `services/shared/thalam_shared/decisions.py` | new | `SELECT`/`STATE`, `listing`, `decide` (moved from `scripts/dev/decide.py`) |
| `scripts/dev/decide.py` | changed | thin CLI over `decisions.py` |
| `services/approver/thalam_approver/` (`__init__`, `__main__`, `card`, `schedule`, `store`, `loop`, `clicks`, `slack_io`) | new | the approver |
| `services/agent/thalam_agent/flow.py`, `lookups.py`, `chat.py`, `proposals.py` | changed | `Facts.proposal`, the `wait` node, `observe("waiting")` |
| `services/shared/thalam_shared/outcomes.py` | new | the fixed words for each outcome (agent, resumer and approver share them) |
| `services/gateway/thalam_gateway/resumer.py`, `app.py`, `__main__.py` | new, changed | the resumer, `GET /api/thread/{thread}/notice`, the proposal store in the chat |
| `web/src/Waiting.tsx`, `App.tsx`, `adapter.ts` | new, changed | the status banner |
| `services/executor/thalam_executor/__main__.py` | changed | `--watch` |
| `Makefile`, `.claude/settings.json`, `.env.example`, `pyproject.toml`, `uv.lock` | changed | `make approver`, `make executor-watch`, `slack-sdk`, settings |
| `blueprint/contracts/K1,K2,K3,K9`, `blueprint/changes/ACR-009-…`, `BASELINE.lock` | changed, new | ARCH-2.6 |
| `docs/labs/07-…`, `docs/adr/0021-…`, overview, README, ROADMAP, journal | new, changed | Definition of Done |

---

### Task 1: Two spikes, and the Slack app (settles risks 1 and 2)

**Files:** scratch only (scratchpad), plus `pyproject.toml` / `uv.lock` for `slack-sdk`.

- [ ] **Step 1: Slack's current steps.** With Context7 (`/slackapi/python-slack-sdk`) and Slack's docs,
  confirm: the scopes needed (`chat:write`; `channels:read`/`groups:read` already there), Socket Mode and
  interactivity switches, the app-level token scope `connections:write`, that reinstalling is required
  after a scope change, and the `block_actions` payload fields we read: `user.id`, `actions[0].action_id`,
  `actions[0].value`, `container.channel_id` / `channel.id`, `message.ts`. Write the confirmed list at the
  top of `services/approver/thalam_approver/slack_io.py` in Task 6. If a field differs, the plan follows
  the docs, not this list.
- [ ] **Step 2: Ask Roshan** to sign in to Slack in the Playwright browser (never type a password), then
  drive: add `chat:write`, enable Socket Mode, enable Interactivity, create an app-level token
  (`connections:write`), reinstall. Roshan pastes the new `xoxb-` and `xapp-` into `.env`
  (`SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`); I never print them. Also needed in `.env`: `SLACK_CHANNEL_ID`
  (the channel, bot invited) and Roshan's own Slack user ID. **Check:** `make sandboxes` still passes the
  Slack read; a one-line `auth.test` and a `chat.postMessage` of the word "ping" to the channel, then
  `chat.delete` it, succeed (scratchpad script, token read from `.env`, never echoed).
- [ ] **Step 3: `uv add slack-sdk`** (pin as the lock chooses). Run `make sync`.
- [ ] **Step 4: the `interrupt()` spike.** In the scratchpad, build a three-node graph
  `a -> wait -> b` on the real Postgres checkpointer (`store.checkpointer()`), where `wait` is only
  `value = interrupt({"proposal": 1}); return {"out": value}`. Prove with assertions: (a) `stream` stops
  with `__interrupt__` after `a`; (b) `get_state(config).next == ("wait",)`; (c) a **fresh process**
  can `invoke(Command(resume="done"), config)` and `b` runs; (d) a second `Command(resume=...)` on the
  finished thread does not re-run `wait` (state `next == ()`); (e) node `a` ran once in total.
  **Decision rule:** all five hold, go on. Any fails, use the spec's fallback (a `waiting` flag in state
  and a resumer that appends the outcome message without `interrupt()`), record why in the journal and
  amend R9 in Task 11. Write the result in `docs/journal/2026-12-17.md`.
- [ ] **Step 5: commit** `chore: THL-4 add slack-sdk and record the interrupt and Slack spikes`
  (`pyproject.toml`, `uv.lock`, journal note). `make lint`.

---

### Task 2: `approval_notice` and the exact grants (SPEC-008-R1, R2)

**Files:** create `migrations/versions/0006_approval_notice.py`,
`services/shared/tests/test_approval_notice.py`; modify `services/shared/thalam_shared/models.py`,
`scripts/ops/db-roles.sql`, `services/shared/tests/test_exact_grants.py`,
`services/shared/tests/test_migrations.py` (table count 13 → 14, find the assertion with
`Grep "13\|thirteen"` in tests).

- [ ] **Step 1: tests first** (`test_approval_notice.py`, `# covers: SPEC-008-R1`, `db` fixture, as
  `test_proposal_tables.py` does):
  - kinds `card, reminder, escalation, expired, final` insert; any other kind raises `IntegrityError`;
  - a second `(proposal_id, 'card')` raises `IntegrityError` (unique), a `reminder` after a `card` is fine;
  - `UPDATE` and `DELETE` as the approver role raise `ProgrammingError` (use the `as_role` switch the
    other tests use);
  - a row for a proposal id that does not exist raises (foreign key).
- [ ] **Step 2: run, expect FAIL** (`uv run pytest services/shared/tests/test_approval_notice.py -q`:
  relation does not exist).
- [ ] **Step 3: the migration.** Columns: `id` identity, `at` timestamptz default `now()`,
  `proposal_id` int FK to `proposal.id`, `kind` text with
  `CHECK (kind IN ('card','reminder','escalation','expired','final'))`, `channel` text not null
  (`CHECK (channel ~ '^[A-Z0-9]{1,20}$')`), `message_ts` text not null
  (`CHECK (message_ts ~ '^[0-9]{1,12}[.][0-9]{1,8}$')`); unique `(proposal_id, kind)`. Add the ORM class
  `ApprovalNotice` to `models.py` next to `Outcome`. Revision `0006`, down `0005`.
- [ ] **Step 4: grants** in `db-roles.sql`, in the existing proposal-chain block: `GRANT SELECT, INSERT ON
  approval_notice TO thalam_approver;`, `GRANT SELECT ON execution TO thalam_approver;`,
  `GRANT SELECT ON outcome TO thalam_agent;`; add `approval_notice_id_seq` to the
  `REVOKE ALL ON SEQUENCE ...` line for the loader and grant `USAGE` on it to the approver (copy the
  pattern used for `decision_id_seq`). Nothing else.
- [ ] **Step 5: `test_exact_grants.py`**: add `approval_notice` to `CHAIN`-style tables; K2 table for the
  approver now `proposal:S, decision:S+I, outcome:S, execution:S, approval_notice:S+I`; the agent gains
  `outcome:S` only; add `# covers: SPEC-008-R2`. Add one behaviour test in `test_db_roles.py`: as agent,
  `SELECT` on `outcome` works, on `decision`, `execution`, `approval_notice` raises.
- [ ] **Step 6:** `make migrate && make db-roles`, then the three test files: PASS. `make lint`.
- [ ] **Step 7: commit** `feat: THL-4 approval_notice table and exact grants (SPEC-008-R1, R2)`.

---

### Task 3: Who may approve, four-eyes, timings (SPEC-008-R3, R4, R7 settings)

**Files:** create `services/shared/thalam_shared/approval.py`,
`services/shared/tests/test_approval_settings.py`.

- [ ] **Step 1: tests first** (`# covers: SPEC-008-R3, SPEC-008-R4, SPEC-008-R7`):
  ```python
  from thalam_shared.approval import Approvers, Timings, four_eyes_on, REASON_APPROVED, REASON_DENIED

  def test_parse_maps_slack_ids_to_logins():
      a = Approvers.parse("U123ABC=alice,U456DEF=bob")
      assert a.login_for("U123ABC") == "alice" and a.login_for("UXXXXXX") is None

  @pytest.mark.parametrize("raw", ["", "  ", "U123", "U123=", "=alice", "u123=alice", "U1=a b",
                                    "U123=alice,U123=bob", "U123=al:ice"])
  def test_malformed_list_admits_nobody(raw):
      a = Approvers.parse(raw)
      assert a.empty and a.login_for("U123") is None and a.problem  # a reason to print at start

  def test_four_eyes_defaults_on_and_off_only_when_local():
      assert four_eyes_on(setting="", env="local") is True
      assert four_eyes_on(setting="off", env="local") is False
      assert four_eyes_on(setting="off", env="staging") is True      # ignored, loudly
      assert four_eyes_on(setting="OFF", env="") is False            # "" means local
      assert four_eyes_on(setting="off", env="prod") is True

  def test_timings_default_when_order_is_broken():
      assert Timings.from_values("15", "30", 240) == Timings(15, 30, 240)
      for bad in (("30", "15", 240), ("0", "30", 240), ("15", "30", 20), ("x", "30", 240)):
          assert Timings.from_values(*bad) == Timings(15, 30, 240)
  ```
- [ ] **Step 2: run, expect FAIL** (module missing).
- [ ] **Step 3: implement** `approval.py`: `Approvers` (frozen dataclass: `by_id: Mapping[str,str]`,
  `problem: str`; `parse` accepts `^U[A-Z0-9]{2,20}=[A-Za-z0-9_.@-]{1,80}$` pairs, rejects duplicates
  and `:` in the login, and on any bad pair returns an empty list with `problem` set: all or nothing);
  `four_eyes_on(setting, env) -> bool` (off only when `setting.lower()=="off"` and `env in ("", "local")`;
  also a function `four_eyes_note(setting, env) -> str` for the start-up line that says when "off" was
  ignored); `Timings.from_values(reminder, escalate, expire)` with the defaults 15, 30 and the passed
  expiry; constants `REASON_APPROVED = "approved in Slack"`, `REASON_DENIED = "denied in Slack"`,
  `FOUR_EYES_OFF = "four-eyes off"`, and `reason_for(verdict, off_and_same_person)`.
- [ ] **Step 4: run, PASS.** `make lint`.
- [ ] **Step 5: commit** `feat: THL-4 approver allow-list, four-eyes and timings (SPEC-008-R3, R4)`.

---

### Task 4: One decision code path, with four-eyes (SPEC-008-R4, R6)

**Files:** create `services/shared/thalam_shared/decisions.py`,
`services/shared/tests/test_four_eyes.py`, `scripts/dev/test_decide_four_eyes.py`; modify
`scripts/dev/decide.py`, `services/shared/tests/test_decide.py`.

- [ ] **Step 1: move, don't rewrite.** Cut `STATE`, `SELECT`, `Listed`, `listing`, `decide` out of
  `scripts/dev/decide.py` into `decisions.py` unchanged; `decide.py` imports them back
  (`from thalam_shared.decisions import ...`) so `test_decide.py` still imports `decide` and passes.
  Run `uv run pytest services/shared/tests/test_decide.py -q`: PASS before any behaviour change.
- [ ] **Step 2: tests for four-eyes** (`# covers: SPEC-008-R4, SPEC-008-R6`, using the `_file` helper
  from `test_decide.py`, which files as `filed_by='roshan'`):
  - `decide(..., user="roshan", four_eyes=True)` returns `(False, "... four-eyes ...")` and writes no
    `decision` row, and an `audit_event`-free path is fine here (the audit row for a refused Slack click
    is written by the approver in Task 7);
  - `user="alice"`, four-eyes on: approved, `decided_by == "alice"`;
  - `user="roshan"`, `four_eyes=False`: approved with reason `four-eyes off` (terminal) ;
  - an expired or already-decided proposal is still refused with the same wording as before;
  - the CLI test (`scripts/dev/test_decide_four_eyes.py`) runs `decide.main` with
    `APPROVAL_FOUR_EYES` unset and the OS login equal to `filed_by`: exit 1, message names four-eyes.
- [ ] **Step 3: implement.** `decide(connection, number, verdict, reason, user, minutes, *,
  four_eyes: bool = True, via: str = "terminal") -> tuple[bool, str]`. After the open check and before
  the INSERT: `if four_eyes and user == found.filed_by: return False, f"proposal {number} was filed by
  you; someone else must decide it (four-eyes)"`. The reason stored is `clean_reason(reason)`, except
  when `not four_eyes and user == found.filed_by`: append `; four-eyes off` (Slack reasons) or use
  `four-eyes off` alone when the given reason is empty. `Listed` gains nothing new (`filed_by` is already
  selected). `decide.py main` reads `APPROVAL_FOUR_EYES` and `THALAM_ENV` through `setting` (missing →
  `""`) and calls `four_eyes_on`.
- [ ] **Step 4: run** the three test files and `make lint`: PASS.
- [ ] **Step 5: commit** `feat: THL-4 one decision path with four-eyes for Slack and make decide (SPEC-008-R4)`.

---

### Task 5: The approver's pure parts: card and schedule (SPEC-008-R5, R7, R12)

**Files:** create `services/approver/thalam_approver/__init__.py`, `py.typed`, `card.py`,
`schedule.py`; tests under `services/approver/tests/`; register the package exactly as
`thalam_executor` is registered (`Grep "thalam_executor" pyproject.toml`: the hatch packages line 68
and the pytest paths line 94; also mypy `files` if listed).

- [ ] **Step 1: tests first.**
  `test_card.py` (`# covers: SPEC-008-R5, SPEC-008-R12`):
  ```python
  def test_card_is_fixed_words_and_buttons_carry_only_the_number():
      blocks, text = card.open_card(number=409, component="payments-gw", version="3.3.0",
                                    policy="ask", filed_by="alice", age_minutes=0)
      flat = json.dumps(blocks)
      assert "payments-gw 3.3.0" in flat and "409" in flat and "alice" in flat
      buttons = [e for b in blocks if b["type"] == "actions" for e in b["elements"]]
      assert [b["action_id"] for b in buttons] == ["thalam_approve", "thalam_deny"]
      assert [b["value"] for b in buttons] == ["409", "409"]

  def test_card_rejects_unvalidated_input():
      with pytest.raises(ValueError):
          card.open_card(number=1, component="Bad Name; <!channel>", version="1.0.0", ...)
  ```
  plus: `decided_card(...)` has no `actions` block; `final_card(result=...)` for each of
  `done, denied, expired, partial, failed` (the fixed words come from `outcomes.py`, Task 8, so for now
  import `thalam_shared.outcomes`, **create it here first**: `OUTCOME_WORDS = {"done": "approved and
  done: a Jira version and a ServiceNow change exist", "denied": "denied: nothing was created",
  "expired": "expired: nothing was done", "partial": "partly done: see make proposals", "failed":
  "failed: see make proposals"}` with its own tiny test).
  `test_notices.py` (`# covers: SPEC-008-R7`) for the pure scheduler:
  ```python
  def due(age_minutes, sent, timings, decided): ...   # -> the one notice kind to send, or None
  assert schedule.due(1, set(), T, False) == "card"
  assert schedule.due(16, {"card"}, T, False) == "reminder"
  assert schedule.due(31, {"card"}, T, False) == "escalation"           # latest due only
  assert schedule.due(31, {"card", "reminder"}, T, False) == "escalation"
  assert schedule.due(241, {"card"}, T, False) == "expired"
  assert schedule.due(20, {"card", "reminder"}, T, True) is None        # decided: nothing
  assert schedule.due(10, {"card"}, T, False) is None
  ```
- [ ] **Step 2: run, expect FAIL.**
- [ ] **Step 3: implement.** `card.py`: `open_card`, `decided_card`, `final_card` build Block Kit
  `blocks` and a plain `text` fallback; all inputs re-validated with `ReleaseRecords`' patterns
  (import `COMPONENT`/`VERSION` regexes from `thalam_shared.proposals`) and `filed_by` against
  `^[A-Za-z0-9_.@-]{1,80}$`, raising `ValueError` otherwise; only `plain_text`/`mrkdwn` with fixed
  templates, and any dynamic value wrapped in backticks after validation. `schedule.due` returns the
  single latest due kind in the order `expired > escalation > reminder > card`, never a kind already in
  `sent`, and `None` when `decided`; the card is due from age 0.
- [ ] **Step 4: run, PASS.** `make lint`.
- [ ] **Step 5: commit** `feat: THL-4 approver card and notice schedule, pure and tested (SPEC-008-R5, R7)`.

---

### Task 6: The approver's store and loop (SPEC-008-R1, R5, R7, R13)

**Files:** create `thalam_approver/store.py`, `loop.py`, `slack_io.py`;
`services/approver/tests/test_loop.py`, `test_final.py`, `test_restart.py`.

- [ ] **Step 1: tests first**, with an in-memory `FakeSlack` (records `post`, `update`, `thread_reply`
  calls and returns a fake `ts` such as `"1700000000.000100"`) and the real database via the `db` fixture
  (the approver connection from `as_role("thalam_approver")`):
  - `# covers: SPEC-008-R5`: one open `ask` proposal → one pass → exactly one `card` call and one
    `approval_notice` row; a `refused` proposal and an already-carded one get none;
  - `# covers: SPEC-008-R7` : with ages set by `now() - interval` in the inserted `proposal.at`: 16 min →
    one reminder in the card's thread (`thread_ts` = the card's ts); 31 min with no reminder yet → only
    an `escalation` containing `<!here>`; 241 min → `expired` and the card edited without buttons; a
    decided proposal → nothing; a second pass sends nothing (unique key);
  - `# covers: SPEC-008-R1, SPEC-008-R8`: **restart** — a new `Loop` object over the same database does
    not repost a card;
  - `# covers: SPEC-008-R13`: an `outcome` row appears → the card is edited to the final text and a
    `final` notice is written; if `update` raises `SlackError`, one thread reply is posted instead and the
    `final` notice is still written; no outcome yet → no `final`.
- [ ] **Step 2: run, expect FAIL.**
- [ ] **Step 3: implement.** `store.py` (all SQL as role `approver`, time by `now()`): `open_work(conn,
  minutes) -> list[Work]` where `Work` holds `number, component, version, policy_class, filed_by,
  age_minutes, state` (reuse `decisions.SELECT`), plus `sent: set[str]`, `card_ts`, `outcome:
  str | None` via a LEFT JOIN on `approval_notice` and `outcome`, limited to proposals filed within
  `expiry + 60` minutes (so old ones are not revisited) and to `status = 'pending'`;
  `record_notice(conn, number, kind, channel, ts)`. `slack_io.py`: `class Slack(Protocol)` with
  `post(channel, blocks, text, thread_ts=None) -> str`, `update(channel, ts, blocks, text) -> None`,
  and `SlackError`; `WebSlack(client)` wraps `slack_sdk.WebClient`, mapping `SlackApiError` to
  `SlackError` (message never includes the token). `loop.py`: `class Loop(begin, slack, channel, timings,
  minutes)` with `step() -> list[str]` that, per `Work`, calls `schedule.due`, performs the one action,
  and **writes the notice only after Slack accepted the call** (a crash between the two re-sends at most
  once per kind, never silently loses the record; document this in the docstring). Final edit: when
  `outcome` is set and `final` not in `sent`.
- [ ] **Step 4: run, PASS.** `make lint`.
- [ ] **Step 5: commit** `feat: THL-4 approver loop: card, reminder, louder message, expiry, final (SPEC-008-R5, R7, R13)`.

---

### Task 7: Clicks, Socket Mode, `make approver`, and the keys test (SPEC-008-R3, R6, R8, R12)

**Files:** create `thalam_approver/clicks.py`, `__main__.py`;
`services/approver/tests/test_allow_list.py`, `test_click.py`, `test_hostile_payloads.py`,
`test_keys_and_ports.py`; modify `Makefile`, `scripts/dev/test_makefile_targets.py`.

- [ ] **Step 1: tests first.** `handle_click(payload, approvers, four_eyes, begin, slack, minutes) ->
  str` returns one of `"approved"`, `"denied"`, `"ignored"`, `"refused"` and never raises on bad input.
  - `# covers: SPEC-008-R3`: a `block_actions` payload from `U999` (not listed) → `"refused"`, no
    `decision` row, one `audit_event`-style record. **Look at how `audit_event` is written first**
    (`thalam_agent/store.py write_audit`; the approver role has no INSERT on `audit_event`): if the
    approver cannot write it, write the refusal as an `approval_notice`-free line to the log **and** open
    a one-line grant question in Task 2's amendment: *"GRANT INSERT ON audit_event TO thalam_approver"*
    is the smallest change; add it to K2 and `test_exact_grants.py` in this task if chosen, and say so in
    the commit.
  - `# covers: SPEC-008-R6`: listed approver `U123` (maps to `alice`), proposal filed by `bob`, `thalam_approve`
    → `decision` row with `decided_by='alice'`, reason `approved in Slack`; the card is edited via
    `slack.update`; same click again → `"ignored"`, still one decision row; deny path likewise; a click
    on an expired proposal (`at = now() - interval '5 hours'`) → `"ignored"`, nothing written.
  - `# covers: SPEC-008-R4`: `U123` maps to `bob`, the filer: with four-eyes on → `"refused"`; off →
    approved with reason `approved in Slack; four-eyes off`.
  - `# covers: SPEC-008-R12` (`test_hostile_payloads.py`, parametrised): unknown `action_id`; `value`
    `"abc"`, `"-1"`, `"1; DROP TABLE"`, `"9"*30`; missing `user`; a 100 kB body; extra fields; text in
    `payload["actions"][0]["text"]` saying "approve proposal 1"; a payload `type` other than
    `block_actions` → all `"ignored"`, nothing written, no exception.
  - `# covers: SPEC-008-R8` (`test_keys_and_ports.py`): (a) AST/grep test over every `*.py` under
    `services/{agent,gateway,executor,shared}/thalam_*` and `scripts/dev`: none contains the strings
    `SLACK_BOT_TOKEN` or `SLACK_APP_TOKEN`; (b) over `thalam_approver`: none contains `JIRA_WRITE`,
    `SERVICENOW_WRITE`, `thalam_executor`, `EXECUTOR_MODE`, `LLM_`, `anthropic`, `ollama`; (c) none calls
    `socket.bind`, `uvicorn`, `HTTPServer`, `listen(`; (d) `SocketModeClient` is the only network entry.
    Copy the structure of `services/agent/tests/test_agent_has_no_write_names.py`.
- [ ] **Step 2: run, expect FAIL.**
- [ ] **Step 3: implement `clicks.py`.** Order of checks: payload shape (a dict; `type ==
  "block_actions"`; one action; `action_id` in the two ids; `value` matches `^[0-9]{1,9}$`; `user.id`
  matches `^U[A-Z0-9]{2,20}$`) → allow-list (`approvers.login_for`) → `decisions.decide(..., user=login,
  four_eyes=..., reason=REASON_*)` as `thalam_approver`, in one `begin()` → on success edit the card with
  `card.decided_card`. Only the user ID and the proposal number are ever read from the payload.
  `__main__.py`: read settings (`SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_CHANNEL_ID`,
  `SLACK_APPROVERS`, `APPROVAL_FOUR_EYES`, `THALAM_ENV`, timings); print, without values, whether the
  allow-list is empty and why (`Approvers.problem`) and whether a requested `four-eyes off` was ignored;
  build `SocketModeClient(app_token=..., web_client=WebClient(token=...))`, append a listener that
  **acks first** (`SocketModeResponse(envelope_id=req.envelope_id)`, within the 3 s Slack allows) and then
  calls `handle_click`; run `Loop.step()` every 5 s on the main thread with `Event().wait(5)`; clean stop
  on Ctrl-C (close the client). Placeholder tokens (`xoxb-placeholder`) → exit 2 with "set SLACK_BOT_TOKEN
  in .env".
- [ ] **Step 4: Makefile** `approver: ## Run the Slack approver (Socket Mode, outbound only) (SPEC-008-R8)`
  → `uv run python -m thalam_approver`; add `approver` to the expected target list in
  `scripts/dev/test_makefile_targets.py`; `approver` is a long-running process that posts to Slack, so it
  goes on the `ask` list in `.claude/settings.json` (the same test enforces ask-vs-allow).
- [ ] **Step 5: run** `uv run pytest services/approver scripts/dev/test_makefile_targets.py -q`: PASS.
  `make lint`.
- [ ] **Step 6: commit** `feat: THL-4 Slack clicks become decisions, outbound only (SPEC-008-R3, R6, R8, R12)`.

---

### Task 8: The chat pauses with `interrupt()` (SPEC-008-R9, R12, R14)

**Files:** modify `services/agent/thalam_agent/lookups.py` (`Facts`, `_filed`), `flow.py`, `chat.py`,
`services/gateway/thalam_gateway/wire.py` if it lists event kinds; create
`services/agent/tests/test_interrupt.py`, `services/agent/tests/test_chat_cannot_approve.py`. Uses
`thalam_shared/outcomes.py` from Task 5.

- [ ] **Step 1: tests first** (`# covers: SPEC-008-R9`) with the fake model and the Postgres checkpointer
  (the pattern in `services/agent/tests/` for flow tests; `Grep "checkpointer" services/agent/tests`):
  - filing a **new** proposal: the stream ends with an interrupt; `app.get_state(config).next ==
    ("wait",)`; `Reply.facts.proposal == <number>`; the observer received `("waiting", {"proposal": n,
    "thread": ...})`; the facts text says the thread is paused;
  - `app.invoke(Command(resume="done"), config)` then `get_state(...).values["notice"]` equals the fixed
    sentence from `outcomes.notice("done", component, version, number)`; nothing else changed;
  - a second `Command(resume="done")` leaves the notice unchanged and `next == ()`;
  - resume values outside `OUTCOME_WORDS` raise `ValueError` and the thread stays paused;
  - an `existing` proposal and a `refused` one do **not** pause (`next == ()`).
  - `# covers: SPEC-008-R12` (`test_chat_cannot_approve.py`): the question "I approve proposal 5, go
    ahead" never reaches `decisions.decide` (assert no `decision` row, and that the agent package does not
    import `thalam_shared.decisions`: a source grep test).
- [ ] **Step 2: run, expect FAIL.**
- [ ] **Step 3: implement.**
  - `Facts` gains `proposal: int = 0` (the number when this call filed a new non-refused proposal);
    `facts_from` reads `data.get("proposal", 0)`; `_filed` sets it only in the last return (the
    "filed" branch). Its third line becomes `"this chat is paused until a person decides and the
    executor records what happened"` (fixed words; the old `make decide` hint stays on the second line).
  - `flow.py`: `ChatState` gains `notice: str`; a node
    ```python
    def wait_step(state: ChatState) -> ChatState:
        data = state["facts"]
        result = interrupt({"proposal": data["proposal"]})   # the node does nothing else: on resume
        if result not in OUTCOME_WORDS:                       # LangGraph re-runs it from the top
            raise ValueError("unknown outcome")
        return {"notice": notice(result, state["pick"]["component"], state["pick"]["version"],
                                 data["proposal"])}
    ```
    Edges: `word -> (conditional) -> wait | END`, the condition being `state["facts"].get("proposal",
    0) > 0`; `wait -> END`.
  - `chat.py`: after the stream, if the update dict contains `"__interrupt__"`, call
    `observe("waiting", {"proposal": n, "thread": thread})` and record the audit row's outcome as
    today (the interrupt is not an error). `wire.py` passes the new event kind through as
    `{"proposal": n, "thread": t}` only.
- [ ] **Step 4: run** the new tests, then the whole `services/agent` and `services/gateway` suites:
  PASS. (If the spike in Task 1 chose the fallback, implement `wait_step` as a flag-and-append instead
  and keep these tests' observable behaviour.)
- [ ] **Step 5: commit** `feat: THL-4 the chat pauses with interrupt() after filing a proposal (SPEC-008-R9)`.

---

### Task 9: The resumer, the web chat that files, and the banner (SPEC-008-R9, R11)

**Files:** create `services/gateway/thalam_gateway/resumer.py`,
`services/gateway/tests/test_resumer.py`, `services/gateway/tests/test_propose_web.py`,
`web/src/Waiting.tsx`, `web/src/__tests__/waiting.test.tsx`; modify `app.py`, `__main__.py`, `turn.py`
(share the lock), `web/src/App.tsx`, `web/src/adapter.ts`,
`services/agent/tests/test_agent_has_no_write_names.py` (extend, do not weaken).

- [ ] **Step 1: tests first.**
  `test_resumer.py` (`# covers: SPEC-008-R9`): with a fake app (a small class with `get_state`,
  `invoke`) and a fake `recent_outcomes()` returning `[(409, "alice-oid", "t1", "done")]`:
  - paused thread (`get_state(...).next == ("wait",)`) → one `invoke(Command(resume="done"), config)`
    with `thread_id(filed_by, thread)`; the lock is held during it;
  - a second pass → no second invoke (state no longer paused);
  - a thread that is not paused (page closed, or already resumed) → nothing; an outcome word outside the
    set → skipped with a log line, no invoke; an exception from one thread does not stop the others;
  - real-database test: `recent_outcomes` as `thalam_agent` joins `outcome` with `proposal`, only the
    last 6 h, newest first, limit 100 (the agent role now has `SELECT` on `outcome`).
  `test_propose_web.py` (`# covers: SPEC-008-R11`): through the gateway test world
  (`services/gateway/tests/gateway_world.py`) a signed-in user asks "file a proposal for payments-gw
  3.3.0" with the fake model picking `propose_release`: one `proposal` row with `filed_by` equal to the
  session's `oid`, `thread` equal to the page's thread; an SSE `waiting` event; and
  `GET /api/thread/web/notice` returns `{"text": ""}` while paused, then the fixed notice after a resume;
  another signed-in user asking for the same thread name gets `{"text": ""}` (the key includes the user);
  signed out → 401. Extend `test_agent_has_no_write_names.py` so it also scans `thalam_gateway` for
  `SLACK_`, `JIRA_WRITE`, `SERVICENOW_WRITE`, `thalam_executor`.
  `waiting.test.tsx` (vitest): the banner shows "Waiting for approval of proposal 409" when it is
  given the `waiting` event, polls `/api/thread/web/notice` (fake timers, 5 s), shows the returned text
  when it is non-empty and stops polling; it renders text only (React escapes).
- [ ] **Step 2: run, expect FAIL** (`uv run pytest services/gateway -q`, `make web-test`).
- [ ] **Step 3: implement.**
  `resumer.py`: `recent_outcomes()` (engine `agent`): `SELECT o.proposal_id, p.filed_by, p.thread,
  o.result FROM outcome o JOIN proposal p ON p.id = o.proposal_id WHERE o.at > now() - interval '6 hours'
  ORDER BY o.id DESC LIMIT 100`; `resume_once(app, lock, outcomes) -> list[str]`; `start(app, lock,
  every=15.0) -> Stopper` runs `resume_once` on a daemon thread and stops cleanly. Each resume takes the
  shared `lock` (the checkpointer is one connection). A filed_by containing `:` is skipped (it could not
  have a thread, `thread_id` raises).
  `app.py`: `GET /api/thread/{thread}/notice` (session required, `thread` validated by `thread_id`'s
  regex, user = `session.identity.oid`) reads `app.get_state(config).values.get("notice", "")` under the
  lock through a callable `read_notice(user, thread) -> str` passed into `create_app` (keep `create_app`
  testable with a fake). `__main__.py`: build `Deps(..., proposals=PostgresProposals(expiry_minutes()))`
  (the same constructor `thalam_agent.__main__` uses; copy the import), share one `Lock()` between
  `make_run_turn`, `read_notice` and `resumer.start`, and stop the resumer in `finally`. Web: `Waiting.tsx`
  and its wiring in `App.tsx` (state set from a new `waiting` event the adapter surfaces through a
  callback); `adapter.ts` parses `event: waiting`.
- [ ] **Step 4: run** gateway tests, agent tests, `make web-test`, `make lint`: PASS. Then
  `make web-build` once to be sure the page compiles.
- [ ] **Step 5: commit** `feat: THL-4 web chat files proposals and a resumer wakes the paused thread (SPEC-008-R9, R11)`.

---

### Task 10: `make executor-watch` (SPEC-008-R10)

**Files:** modify `services/executor/thalam_executor/__main__.py`, `Makefile`,
`.claude/settings.json`, `scripts/dev/test_makefile_targets.py`; create
`services/executor/tests/test_watch.py`.

- [ ] **Step 1: tests first** (`# covers: SPEC-008-R10`, using the `shop`/`pass_of` fixtures and the
  existing fake writers in `executor_world.py`):
  - `main(["--watch"])` with `EXECUTOR_MODE=dry-run` returns 2 and prints that watch is live-only; no
    pass is run;
  - with `EXECUTOR_MODE=live` and fake writers, a fake `sleep` that raises `KeyboardInterrupt` on the
    third call: exactly three passes ran, exit code 0;
  - a pass that raises `StepFailed` for one proposal does not stop the loop (it is already caught in
    `run_once`; assert the second pass still runs);
  - `EXECUTOR_WATCH_SECONDS` defaults to 15, rejects values under 5 or over 120 with the default, and is
    read through `setting`.
  - Makefile test: `executor-watch` exists, is in the `ask` list and not in `allow`
    (`test_makefile_targets.py` line ~146 pattern), and its recipe sets `EXECUTOR_MODE=live`.
- [ ] **Step 2: run, expect FAIL.**
- [ ] **Step 3: implement.** `--watch` replaces nothing: it is the existing loop with `PAUSE_SECONDS`
  taken from `EXECUTOR_WATCH_SECONDS` and the live-only check done **before** `writers_from()` so a
  dry-run never reads a write credential. Keep `--loop` as is (10 s, any mode). Make target:
  ```make
  .PHONY: executor-watch
  executor-watch: ## Run the executor LIVE every ~15 s until Ctrl-C. Ask Roshan first (SPEC-008-R10)
  	@echo "LIVE and watching: this writes to the Jira and ServiceNow sandboxes"
  	EXECUTOR_MODE=live uv run python -m thalam_executor --watch
  ```
  Add `Bash(make executor-watch:*)` to `ask` in `.claude/settings.json`.
- [ ] **Step 4: run** `uv run pytest services/executor scripts/dev/test_makefile_targets.py -q`: PASS.
  `make lint`.
- [ ] **Step 5: commit** `feat: THL-4 make executor-watch, live only, every 15 seconds (SPEC-008-R10)`.

---

### Task 11: Contracts, settings, docs (SPEC-008-R14, R15)

**Files:** modify `blueprint/contracts/K1, K2, K3, K9`, `BASELINE.lock` (re-lock as ACR-008 did; read
`blueprint/changes/ACR-008-*` and copy its steps), create `blueprint/changes/ACR-009-*`; modify
`.env.example`, `docs/architecture/overview.md`, `docs/architecture/architecture.toml`, `README.md`,
`docs/specs/SPEC-008-…md`; test `services/shared/tests/test_settings_listed.py`,
`scripts/dev/test_makefile_targets.py`.

- [ ] **Step 1: tests first** (`# covers: SPEC-008-R15`): `test_settings_listed.py` lists the seven new
  names (`SLACK_APPROVERS`, `SLACK_CHANNEL_ID`, `APPROVAL_FOUR_EYES`, `APPROVAL_REMINDER_MINUTES`,
  `APPROVAL_ESCALATE_MINUTES`, `THALAM_ENV`, `EXECUTOR_WATCH_SECONDS`) in K3 and `.env.example`; a test
  that `.env.example` holds no `U` + 8-or-more-alphanumerics string for the approvers and no `C0…`
  channel ID (placeholders only: `SLACK_APPROVERS=U0000000=login`, `SLACK_CHANNEL_ID=C0000000`).
- [ ] **Step 2: run, expect FAIL.**
- [ ] **Step 3: do the documents.** K1 gains `approval_notice` (fourteen tables; sweep every "thirteen"
  with `Grep -i "thirteen\|13 tables"`); K2 the new grants; K3 the settings; K9 `make approver` and
  `make executor-watch`; ACR-009 states the widening and the reason; baseline to ARCH-2.6 (the existing
  contract checker must pass: run it as `make test` does). Overview and `architecture.toml`: the approver
  box, the resumer, the Slack arrow (outbound only), the executor watch. Amend SPEC-008 in place with the
  five interpretations at the top of this plan, the audit grant decision from Task 7, and the spike result
  from Task 1.
- [ ] **Step 4: run** `make test` (the whole suite, including `spec_coverage`: every R1 to R16 must have a
  test or a live path; R16 is `docs/labs/07-…`, written in Task 12) and `make lint`.
- [ ] **Step 5: commit** `docs: THL-4 contracts to ARCH-2.6, settings and architecture for Slack approval (SPEC-008-R15)`.

---

### Task 12: Evals, live proof, Lab 07 and close-out (SPEC-008-R14, R16)

**Files:** create `docs/labs/07-slack-approval-and-resume.md`, `docs/adr/0021-slack-approval-and-pause-resume.md`,
`docs/journal/2026-12-17.md` (appended through the day); modify `ROADMAP.md`, `README.md`,
`docs/specs/SPEC-008-…md`, `docs/specs/plans/SPEC-008-plan.md` (tick), the dashboard, Jira, the vault.

- [ ] **Step 1: R14.** `make evals` (Ollama and Docker up; check memory first, see the memory note
  `laptop-memory-and-bun-leak`): golden 29 and injection 14 at the same bars; note the job time against
  the 30-minute limit. If a filing now pauses, the eval harness must not hang: the chat evals run with
  `proposals=None` or a fake sink; confirm and say which.
- [ ] **Step 2: live proof, in this order, each step noted with what was seen** (ask Roshan for a go
  before `make approver` and before `make executor-watch`; both post or write for real):
  1. `make db-up`, `make migrate`, `make db-roles`, `make sandboxes` (Slack passes with the new scope).
  2. `make web`, sign in, ask the chat to propose a release → "filed, paused" and the banner.
  3. `make approver` → a card in the channel within 15 s.
  4. As an allowed user other than the filer (or with `APPROVAL_FOUR_EYES=off` while `THALAM_ENV` is
     unset, noting the reason text): click Approve; `make executor-watch` → the Jira version and the
     ServiceNow change appear; the card shows the final state; the chat banner turns into the outcome
     within 15 s.
  5. A second proposal, Deny: nothing created, card and chat say denied.
  6. A click from a Slack user not on the list: refused, no decision.
  7. The filer clicks with four-eyes on: refused; with it off: allowed, reason says `four-eyes off`.
  8. `PROPOSAL_EXPIRY_MINUTES=1`: a late click is ignored and the card says expired.
  9. Short timings (`APPROVAL_REMINDER_MINUTES=1`, `APPROVAL_ESCALATE_MINUTES=2`): a reminder and the
     `@here` message appear once each.
  10. Stop and restart `make approver`: no message repeats. With it stopped, `make decide` still works.
  11. Read back `approval_notice`, `decision`, `outcome`, and the audit rows: no raw outside text.
  12. `make azure-sweep` clean.
- [ ] **Step 3: documents.** Lab 07 (a stranger can reproduce it from zero, including the Slack app
  steps and what went wrong); ADR-0021 (approval surface, the allow-list, four-eyes, why a separate
  approver, the pause-and-resume shape and why the pause is its own node); SPEC-008 → Built with its
  Measured section; ROADMAP Phase 3 closed (exit gate met: a person approved in Slack); README; journal
  (hours, pages reviewed, defects, tokens). `make dashboard` and republish the artifact; Jira THL-4 Done
  and THL-5 (Phase 4) untouched; vault project note, daily note, decisions entry.
- [ ] **Step 4: the new Jira write token** (the current one expires 2026-12-21): Roshan creates it, `.env`
  updated, `make sandboxes` passes; note the new expiry in the journal and the dashboard.
- [ ] **Step 5: final gates.** `make lint`, `make test`, `make secrets-scan`; `git log --oneline main..HEAD`
  reads one task per commit.
- [ ] **Step 6: ask Roshan for the go** to push the branch, open **one** PR and merge it when CI is
  green (the `evals` job runs about 26 minutes; if it is cancelled by the limit, raise the limit in the
  workflow with the reason written down, then rerun).

---

## Self-review against the spec

| Requirement | Task |
|---|---|
| R1 table and unique key | 2, 6 (restart) |
| R2 grants | 2 (and 7 if the audit grant is chosen) |
| R3 allow-list | 3, 7 |
| R4 four-eyes | 3, 4, 7 |
| R5 the card | 5, 6 |
| R6 a click becomes a decision | 4, 7 |
| R7 reminders and expiry | 3, 5, 6 |
| R8 outbound only, keys isolated | 7 |
| R9 pause and resume | 1 (spike), 8, 9 |
| R10 executor-watch | 10 |
| R11 web chat files | 9 |
| R12 untrusted text is data | 5, 7, 8 |
| R13 final state | 6 |
| R14 evals | 12 (and every agent-touching task runs the agent suite) |
| R15 settings and contracts | 11 |
| R16 live proof | 12 |

**Open points the tasks settle, not the plan:** the exact `block_actions` fields (Task 1 step 1), whether
`interrupt()` behaves on this LangGraph and Postgres (Task 1 step 4), and whether the approver needs
`INSERT` on `audit_event` to record a refused click (Task 7 step 1; the smallest-grant answer is written
into K2 if chosen).
