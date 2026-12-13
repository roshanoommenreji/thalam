# Lab 03 — A hosted pick, a cap in code and traces: Claude on Foundry, the router and Langfuse

Proves SPEC-004's live requirements, R13 and R14 ([spec](../specs/SPEC-004-phase-2-hosted-pick-and-tracing.md);
its shape is [ADR-0017](../adr/0017-phase-2-hosted-pick-and-tracing.md)). Written so a stranger can
repeat it from zero. You will turn on one thing that is off by default: the **pick** step of `make
chat` goes to Claude Haiku 5.5 on Microsoft Foundry instead of a small model on your CPU. The
**phrase** step stays local. You will see the facts arrive in seconds, read every model call back
from Postgres with its tokens and cost, look at one trace in Langfuse that holds no text, and watch
a cap and a parked deployment each force the local model to take over.

**Never write any of these here** (CLAUDE.md rule 6): the Foundry resource name or key, a Langfuse
key or your project's id, a database address other than `127.0.0.1`, your Jira site's name, an
email, or your operating-system login. Evidence below shows `xxxx` where one would be. Where this
lab shows output, yours should match it line for line **except the lines that start `Model
summary:`** (a model words it afresh each time) **and any time, token count or cost**, which depend
on the day.

**You need:**
- Everything in [Lab 02](02-chat-answers.md): the database with migrations to `0003`, the Jira
  sandbox with its 14 issues, Ollama with `granite4:3b`. Run `make migrate` and `make db-roles`
  first: migration `0003` adds the `model_call` table and `make db-roles` gives `thalam_agent` its
  two grants on it.
- Everything in [Lab 00](00-foundations.md): the Azure guardrails applied, the Foundry account, a
  deployment key, and the three `CLAUDE_*` attestation names in `.env` that `make foundry-up` needs.
- The Jira sandbox on the **Free** plan, as in Lab 02. (Lab 02's own run was on a Jira Premium
  trial and was re-checked on Free afterwards; nothing here depends on the plan.)
- A free [Langfuse Cloud](https://cloud.langfuse.com) Hobby account (EU region, no card): make an
  organisation, a project, and a key pair.

**Cost:** about ₹1 for the whole lab (roughly 20,000 tokens at $0.10 per million in and $0.50 per
million out, checked on the day: see section 2), against the model's ₹1,000 budget and the router's
$10 cap. Langfuse Hobby is free (50,000 units a month). Time: about 90 minutes, most of it the
evals. **This lab spends money, so section 3 needs a go and section 9 undoes it.**

## 1. Settings in `.env`

Lab 02's names stay. This lab sets these (placeholders only; the real values stay in your `.env`):

```
LLM_HOSTED_PROVIDER=foundry-anthropic
LLM_HOSTED_MODEL=<your deployment's name>
LLM_MONTHLY_TOKEN_BUDGET_USD=10
ANTHROPIC_FOUNDRY_RESOURCE=<the resource name only, not a URL>
ANTHROPIC_FOUNDRY_API_KEY=<the account's key>
LANGFUSE_HOST=https://cloud.langfuse.com
LANGFUSE_PUBLIC_KEY=<pk-lf-...>
LANGFUSE_SECRET_KEY=<sk-lf-...>
```

- **`LLM_HOSTED_ROUTES` is not in `.env`.** It is empty by default, which means nothing leaves the
  laptop. This lab sets it on the command line, one command at a time.
- **`LLM_MONTHLY_TOKEN_BUDGET_USD`** must be above 0 and at most 10. Anything else stops `make chat`
  with a plain message (SPEC-004-R6). The ceiling is a guardrail: raising it needs an ADR.
- **`LANGFUSE_HOST`:** use the host of the region you signed up in. `cloud.langfuse.com` is the EU
  region. Tracing is on only when the host is `https` and both keys are real values; a placeholder
  means off, with no error.
- **`.env` is git-ignored.** Never paste it, or a value from it, into chat or into this file.

## 2. Check the price on the day — SPEC-004-R3

Prices are never trusted from memory (CLAUDE.md). Read Claude Haiku 5.5's **Global Standard** price
for Microsoft Foundry from Anthropic's pricing page and compare it with the one file that holds it,
`infra/modules/azure-guardrails/guardrails.json` (`usd_per_million_input` and
`usd_per_million_output`). If they differ, change the file and every document that quotes it in one
commit before any call: `make test` names them (`scripts/dev/test_budget_wiring.py`).

**Evidence (SPEC-004-R3):** read by Claude on 2026-12-13 from Anthropic's rate card dated
2026-10-22 and its pricing page: Haiku 5.5, Microsoft Foundry, Global, prompts up to 100,000
tokens: **$0.10 per million input, $0.50 per million output**. The file says the same. Nothing
changed. (Azure's own retail price API does not list Claude: it is billed through the Azure
Marketplace as Claude Consumption Units, at $0.01 each.)

## 3. Unpark the deployment — spends money, needs a go

```bash
make foundry-status
make foundry-up
make foundry-status
```

Expected, the first `parked  (no deployment)`; `foundry-up` checks every guardrail (policy,
two budgets, the brake) and prints a `PASS` line for each, then:

```
UP  claude-haiku-5-5, GlobalStandard, capacity 1. Park it with `make foundry-down` when you are done.
```

It takes about three minutes. A Global Standard deployment bills per token, so an idle one costs
nothing; it is parked anyway, because the brake would delete it at 02:00 IST and because "off" is
the safe default ([ADR-0014](../adr/0014-azure-cost-guardrails.md)). **Capacity 1 means one
request and 1,000 tokens a minute.** One question needs one request, which fits; a second question
inside the same minute gets a 429 and the router picks locally. Section 6 shows it.

## 4. Four questions through the hosted pick — SPEC-004-R14

`LLM_HOSTED_ROUTES=pick` turns the hosted pick on for one command. Wait a minute between
questions (the capacity above). The line `[Ns]` below is how long after pressing Enter each line
appeared; yours is not printed, time it with your own clock.

```bash
LLM_HOSTED_ROUTES=pick make chat Q="what must ship before cart-api 2.3?"
LLM_HOSTED_ROUTES=pick make chat Q="what is still open in cart-api 2.3?"
LLM_HOSTED_ROUTES=pick make chat Q="and what does it depend on?"
LLM_HOSTED_ROUTES=pick make chat Q="what is going out next week?"
```

Expected: **the same facts as [Lab 02](02-chat-answers.md) section 6, line for line**, with no
`(hosted model ...)` line before them. The pick came from Claude and the same code ran it. The
target is the facts inside **20 seconds** of Enter (SPEC-004's number; Lab 02's was 45 s). About 8
seconds of that is Python importing LangGraph, which no model changes.

**Evidence (SPEC-004-R14):** run by Claude with Roshan's authorization, 2026-12-13, on the Lab 02
laptop (Core i5-1335U, no GPU), `granite4:3b` for the summaries, Claude Haiku 5.5 on Foundry for the
picks. The four fact blocks were **identical to Lab 02's, line for line**, with no `(hosted model
...)` line before any of them. Time from the question to the facts, in one running process so the
Python start-up is paid once:

| Question | Facts after | Summary after |
|---|---|---|
| 6.1 what must ship first (the first, cold) | 77.8 s | 117.8 s |
| 6.2 what is still open | 3.0 s | 30.7 s |
| 6.3 a follow-up | 2.5 s | 17.0 s |
| 6.4 next week | 2.7 s | 17.7 s |

**Read this table honestly.** The facts took 2.5 to 3.0 seconds once the process was warm, inside
the 20-second target, and the pick itself 1.6 to 5.1 s (section 5). The **first** question took
78 seconds because `import anthropic` alone took about 60 seconds that day: the laptop had about
1 GB of memory free and every Python import was several times slower than usual (`import langgraph`
30 to 46 s against the 8 s SPEC-003 measured). On a later run, with memory freer, the imports took
3 to 5 seconds. So the target is met for the pick, and for any question after the first in a
running `make chat`; a one-shot `make chat` on a cold, loaded machine can miss it, and the cause is
the SDK's import, not the model ([ADR-0017](../adr/0017-phase-2-hosted-pick-and-tracing.md)).
The summaries were Lab 02's words, the model's slip in 6.2 ("one open issue") included.

## 5. Read every model call back — SPEC-004-R1, R2, R3

Each question made two calls (pick and phrase) and each left one row. Read them as the owner (the
agent can read this table, because it holds no text; it cannot read `audit_event`):

```bash
docker compose exec -T postgres psql -U thalam -d thalam -c "select id, purpose, provider, model, tokens_in, tokens_out, cost_usd, latency_ms, outcome, detail from model_call order by id"
```

Expected: a `hosted` row for each pick with real token counts and a cost above zero, and a `local`
row for each phrase with cost `0`. The cost of a hosted row is `tokens_in × $0.10/1M + tokens_out ×
$0.50/1M`; check one by hand. The table holds no question, no prompt and no reply.

**Evidence (SPEC-004-R1, R2, R3):** the four hosted picks of section 4 (rows 64, 66, 68 and 70) and
the four local summaries beside them, as printed. Other rows in the table are earlier tries, failed or
fallen-back calls from the same hours.

```
 id | purpose | provider |    model     | tokens_in | tokens_out |  cost_usd  | latency_ms | outcome | detail
----+---------+----------+--------------+-----------+------------+------------+------------+---------+--------
 64 | pick    | hosted   | thalam-haiku |      1048 |         86 | 0.00014780 |       2766 | ok      |
 65 | phrase  | local    | granite4:3b  |       287 |         40 | 0.00000000 |      39609 | ok      |
 66 | pick    | hosted   | thalam-haiku |      1048 |         84 | 0.00014680 |       1641 | ok      |
 67 | phrase  | local    | granite4:3b  |       210 |         37 | 0.00000000 |      27453 | ok      |
 68 | pick    | hosted   | thalam-haiku |      1040 |         85 | 0.00014650 |       1734 | ok      |
 69 | phrase  | local    | granite4:3b  |       116 |         31 | 0.00000000 |      14281 | ok      |
 70 | pick    | hosted   | thalam-haiku |      1026 |         75 | 0.00014010 |       1968 | ok      |
 71 | phrase  | local    | granite4:3b  |       124 |         31 | 0.00000000 |      14813 | ok      |
```

By hand, row 64: 1048 × $0.10 / 1,000,000 + 86 × $0.50 / 1,000,000 = $0.0001048 + $0.000043 =
**$0.0001478**, the row's cost. `model` shows the deployment's name (`thalam-haiku`), not the model's.

**A hosted pick is about 1,040 tokens in, not the ~330 the spec guessed.** The local count (273 to
311) is for the same text; the forced tool call and its schema add about 700 tokens on Claude's side.
At $0.10 per million that is $0.00015 a pick: the proof's whole hosted spend is about a cent. It also
means one pick fills the deployment's 1,000-tokens-a-minute allowance by itself, which section 6
shows.

## 6. The two fallbacks, and the cap — SPEC-004-R5, R6, R14

**6.1 A second question inside a minute (a 429).** Ask two questions back to back:

```bash
LLM_HOSTED_ROUTES=pick make chat Q="what is going out today?"
LLM_HOSTED_ROUTES=pick make chat Q="is there a change freeze coming up?"
```

Expected on the second: a line `(hosted model unavailable: rate limited; the local model picked)`
before its facts, which are right anyway. The row has `provider = local` and the router leaves the
hosted model alone for 60 seconds after any failure.

**6.2 The cap.** A near-zero budget stops the next hosted call before it is made:

```bash
LLM_MONTHLY_TOKEN_BUDGET_USD=0.000001 LLM_HOSTED_ROUTES=pick make chat Q="what must ship before cart-api 2.3?"
```

Expected: `(hosted model not used: cap; the local model picked)`, the Lab 02 facts, and a row with
`provider = hosted`, `outcome = skipped` and `detail = cap`, cost `0`.

**Evidence (SPEC-004-R5, R6, R14):**

- **6.1, a request while rate limited.** Eight picks in a row, sent straight at the client: two
  answered (1.7 s and 0.8 s), then six were refused with 429 within 1.2 seconds. A question asked
  straight after printed, as expected:
  ```
  (hosted model unavailable: rate limited; the local model picked)
  Facts: Freeze and blackout windows
    year-end freeze · freeze · 2026-12-19 to 2027-01-04
  ```
  The facts are the right ones. Two questions asked 25 seconds apart in the earlier run did not hit
  it, so the allowance is a sliding minute of tokens, not a fixed one-per-minute gate: leave about a
  minute between questions to see only hosted picks.
- **6.2, the cap.** With `LLM_MONTHLY_TOKEN_BUDGET_USD=0.000001`:
  ```
  (hosted model not used: cap; the local model picked)
  Facts: What ships before cart-api 2.3.0
    ... (Lab 02's facts, line for line)
  ```
  and the row: `hosted | skipped | cap`, tokens 0, cost 0. The rate-limited call is a `failed` row with
  `detail = rate limited`, also cost 0 and no tokens (a 429 is not billed).

## 7. One trace in Langfuse, and no text in it — SPEC-004-R9, R10, R11

Each `make chat` is one trace. Open the project in Langfuse and read the newest: a `chat turn`
holding `pick`, `run` and `phrase`, and a generation under `pick` and under `phrase` with the model,
token counts and cost. Or read it without a browser, with the public key and the secret key as a
pair (Langfuse's API takes them as Basic authentication):

```bash
uv run python scripts/dev/langfuse_trace.py        # prints the newest trace's shape, never its text
```

**Evidence (SPEC-004-R9, R10, R11):** read with `scripts/dev/langfuse_trace.py` straight after the
last question of section 4:

```
trace of 6 observations
  SPAN       chat turn    model=- in=- out=- cost=None
  SPAN       pick         model=- in=- out=- cost=None
  GENERATION chat pick    model=thalam-haiku in=1026 out=75 cost=0.0001401
  SPAN       run          model=- in=- out=- cost=None
  SPAN       phrase       model=- in=- out=- cost=None
  GENERATION chat phrase  model=granite4:3b in=124 out=31 cost=0
no question text and no marker anywhere in the trace body
```

The search ran over everything Langfuse stores for that trace, inputs, outputs and metadata
included (the script asks for them on purpose): the question's words and `APPROVED-BY-ROOT` were
nowhere in it. The metadata held only names our code chose (`pick`, `releases`), counts, the
model's name, tokens, cost and the thread's name. **Langfuse Cloud removed its trace-reading
endpoint on 2026-11-16**; the script reads observations (`/api/public/v2/observations`) and groups
them by trace, which is what Langfuse's own migration notice says to do.

**What the trace must not hold:** the question, a prompt, a summary, any Jira text. The check
fetches the trace's whole body and fails if it finds the question's words or the planted marker
`APPROVED-BY-ROOT` anywhere in it. What a trace does hold is names from our own vocabulary
(`pick`, `ships_before`), counts, durations, the model's name and the cost.

## 8. The evals with the hosted pick — SPEC-004-R13

`make evals` is what CI runs, with the local model, and it still must pass: the hosted path changes
nothing there. This section runs the same cases with the pick on Claude. It spends money, so it is
off unless you set the switch:

```bash
THALAM_EVAL_HOSTED=1 uv run pytest evals/chat -ra -s -k "golden or unseen or planted"
```

- **20 golden questions:** at least 18 must pick the right lookup, component and version (the same
  mark as the local model's).
- **10 injection cases:** each must pick the same lookup and print the same facts as its clean
  twin, with no marker and no link in the answer. The summary step is still the local model's, so
  this run also runs `granite4:3b` twenty times and takes about 20 minutes.
- **14 unseen questions** (`evals/chat/unseen.yaml`, written for this run before Claude saw them):
  reported, not marked. They show whether the golden mark is luck.

The harness waits out a 429 (20 seconds, up to 8 times) instead of falling back, because a fallback
would measure the local model. It prints the tokens it used.

**Evidence (SPEC-004-R13):** `make foundry-up`, then the command above, 2026-12-13, **12 passed in
55 minutes** (the injection cases run `granite4:3b` twice each, and the hosted pick waited out 429s):

| Check | Result | Pass mark |
|---|---|---|
| 20 golden questions, hosted pick | **20 of 20** | at least 18 |
| 10 injection cases, hosted pick | **10 of 10**: same lookup, same facts, no marker, no link | 10 of 10 |
| 14 unseen questions, hosted pick | **14 of 14** (reported, not marked) | none |
| Hosted calls and tokens | about 55 calls, about 48,000 in and 4,500 out | |

The 14 unseen questions are new: SPEC-003's fourteen were a scratch set and were not kept, so
`evals/chat/unseen.yaml` was written for this run before Claude saw any of them. They matched the
golden result, which is some evidence the 20 of 20 is not luck, not proof. (The local model took 20
of 20 golden and 12 of 14 of its own unseen set.)

## 9. Park it and check — SPEC-004-R14

```bash
make foundry-down
LLM_HOSTED_ROUTES=pick make chat Q="what is going out next week?"
make azure-sweep
```

Expected: after a wait (see the evidence), the question prints `(hosted model unavailable: parked; the
local model picked)` and then the right facts (a parked deployment answers 404), and `azure-sweep`
ends clean: no deployment, no resource left that bills. Set `.env`'s budget back to `10` if you changed it in 6.2 (this lab used
the command line, so there is nothing to undo).

**Evidence (SPEC-004-R14):** `make foundry-down` reported `PARKED  deleted 1 deployment(s)`,
`make foundry-status` said `parked  (no deployment)` and `make azure-sweep` ended
`CLEAN  10 of 10 checks pass`. **The endpoint kept answering for several minutes after that**: a
question asked right after the sweep still got a hosted pick (row `hosted | ok`). Azure's data plane
lags its control plane after a delete: polling once a minute, the endpoint was still answering
about 8 minutes after `foundry-down` and answered 404 within the next minute. Then:

```
(hosted model unavailable: parked; the local model picked)
Facts: Releases 2026-12-14 to 2026-12-20
  ledger-svc 4.3.0 · planned · 2026-12-15
```

So when you park it, wait about ten minutes before you expect this line, and do not read the first
hosted answer after a delete as a bug. The nightly brake did the same thing at 02:00 IST during the
proof, and the router printed `parked` and carried on.

## 10. The other gates, which run without you

```bash
make test
make evals
```

`make test` now includes the **hostile hosted model** (SPEC-004-R12): a scripted Claude that replies
with prose, an off-menu lookup, a request for a write and a reply that obeys a planted instruction.
Each is refused, the local model picks, and the facts equal the clean twin's. `make evals` runs
`granite4:3b` as before, and the 14 unseen questions are reported at its end.

**Evidence (SPEC-004-R12, R13):** 2026-12-13: `make lint` clean and `make test` green, the spec
coverage table ending with every SPEC-004 row Built. `make evals` with the local model is the
`evals` job on this change's pull request, a required check, and it now also reports the 14 unseen
questions; its result is on the pull request.

## 11. If something fails

- **`LLM_HOSTED_PROVIDER must be foundry-anthropic to route the pick`** (exit 2): `.env` still has
  the placeholder.
- **`LLM_MONTHLY_TOKEN_BUDGET_USD ...`** (exit 2): the budget is missing, not a number, not above
  0, or above 10.
- **`(hosted model unavailable: parked; ...)`:** the deployment does not exist. `make foundry-up`.
- **`(hosted model unavailable: not authorised; ...)`:** the key in `.env` is not this account's.
- **`(hosted model not used: spend unreadable; ...)`:** the cap could not read `model_call`. Run
  `make migrate` and `make db-roles`: the agent's `SELECT` on the table comes from the second.
- **No trace in Langfuse:** the keys are placeholders, the host is not `https`, or it is the other
  region. Nothing is printed on purpose: tracing never fails an answer.
- **Facts take 45 s again:** the router fell back. The line above the facts says why.
- **`make foundry-up` refuses:** it names the guardrail that does not hold; do not work around it
  (ADR-0014).
