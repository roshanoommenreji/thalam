# SPEC-010 — Phase 5: release notes and the release calendar

- **Status:** Built
- **Roadmap phase / Jira:** Phase 5 · THL-6
- **Approved by / date:** Roshan, 2026-12-17, as written, including the defaults in questions 5 to 11

> `CLAUDE.md` wins over anything written here. Drafted through `superpowers:brainstorming` on
> 2026-12-17 ([ADR-0010](../adr/0010-ai-dlc-spec-driven-workflow.md)). Questions 1 to 4 were asked and
> answered by Roshan; the rest are the AI's defaults, to be approved with this spec.

## Intent

Release notes today are written by hand the night before, from memory, three times (engineers, customers,
the CAB). This slice drafts them from **facts the agent can point to**: the Jira issues in a release and the
merged pull requests behind them. Every line of a note carries the ids of the items it came from, and code
(not the model) rejects any line that cannot be traced. The same facts become three renderings, and a
read-only **release calendar** (an iCal feed and a weekly digest) shows what is going out, when, and which
freezes are in the way. Nothing is published: drafts are stored and read.

```text
make notes COMPONENT=payments-gw VERSION=3.2.1   (role thalam_noter: reads Jira, the graph, sources;
  → facts: jira:FIN-411, pr:payments-gw#212 …     writes only release_notes, release_note_line, release_note_cite)
  → model words each line from its cited facts only (untrusted text flattened, capped, labelled)
  → grounding check (code): every line cites; every cite exists; no new number, key or version
  → fail → that line becomes a plain template line, and the draft says so
  → three audiences: engineering changelog · customer notes · CAB summary

make calendar            → thalam-calendar.ics (RFC 5545, all-day events) + this week's digest
chat: "show the notes for payments-gw 3.2.1" / "what is going out this week?" → reads stored rows
```

## Out of scope

- **Publishing** notes to Confluence, Slack or a Jira release field. That is a later slice through a
  proposal and the executor (rule 3). Here a draft is a stored row and nothing else.
- **Real GitHub or Git reads.** Merged PRs and commits are seeded behind a `Sources` protocol, as Phase 4's
  evidence is (question 1). The Jira scope is real.
- **Writing to an outside calendar** (Google, Outlook). The feed is read-only and subscribed to by URL or
  file; no executor step.
- **Translations, tone settings, templates edited by users.**
- **Hosting** the generator (Phase 7). It runs on the laptop, by hand.

## Numbers

- **Cost: ₹0.** One call to the **local** model per draft. The hosted model is not used: only the pick
  may route to it (SPEC-004-R4), and the noter holds no hosted key. Tokens are measured at the end and
  written in the Measured section. `guardrails.json` and the budgets are untouched.
- **Volume:** a handful of releases a week, a few drafts each; 5 to 40 facts a release.
- **Data sensitivity:** Jira summaries, PR titles and commit text are untrusted. They reach the model only
  as labelled data, and a model line is accepted only if the grounding check passes (R4, R5, R6).
- **Latency:** a draft finishes within **90 s** on the hosted model with the sandboxes up; the calendar
  within **5 s**. Each external read has a 10 s timeout and a failed read leaves the fact out and says so.
- **Freshness:** a draft shows its age and the facts' read time. A draft older than `NOTES_MAX_AGE_MINUTES`
  (default 1440) is shown as stale.
- **Risks to settle in the first tasks:**
  1. **Roles.** A new Postgres role `thalam_noter` (read graph and sources, insert the three notes tables).
     The agent role gets SELECT only. Adding a role touches five places (db, roles, SQL, CI, `.env.example`).
  2. **Grounding strictness.** Too strict and every line falls back to a template; too loose and a model can
     invent a number. The check is pure code and is tuned against the seeded cases first.
  3. **The evals job is near its 50-minute limit.** Add at most three golden questions and one injection
     case; raise the limit with a written reason first if the job would pass it.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Where does merged-PR and commit evidence come from? | Seeded, behind a `Sources` protocol, labelled "seeded" in every output. Jira scope, the graph, change windows and freezes are real reads | 2026-12-17 |
| 2 | Which audiences first? | All three, one template each, from the same facts | 2026-12-17 |
| 3 | How is the text written? | The model words each line; code checks it; a failed line falls back to a template | 2026-12-17 |
| 4 | Calendar and publishing? | Read-only iCal feed plus a weekly digest. Notes are stored drafts, shown in chat and web, nothing published | 2026-12-17 |

Questions 5 and later are the AI's defaults, approved when this spec is:

| # | Question | Proposal |
|---|---|---|
| 5 | What is a "fact"? | One Jira issue in the release's fixVersion (id `jira:KEY`) or one seeded merged PR (id `pr:repo#n`). A fact holds an id, a kind, a capped title, a status, a read time and its source (`jira`, `seeded`) |
| 6 | Can the chat make a draft? | No. A draft writes rows and the agent's only write is a proposal. The chat reads the latest stored draft; if there is none or it is stale it says so and names `make notes`. The agent role gains SELECT on the three notes tables and nothing more |
| 7 | What does the grounding check reject? | A line with no cite; a cite that is not in the draft's fact set; a ticket key, version or number in the line that is not in its cited facts; any URL; any markup. A rejected line is replaced by a template line built from the fact |
| 8 | What differs between audiences? | Engineering: every fact, with ids. Customer: no internal keys, no PR numbers, no component names beyond the product name; facts typed `internal` are left out. CAB: a short risk summary with the latest readiness verdict, change number, window and open items, each cited |
| 9 | What does the calendar contain? | One VEVENT per planned release (from the graph), per ServiceNow change window and per freeze. Stable UIDs, escaped text, folded lines, UTC times. A conflict (a release outside its window, or inside a freeze) is flagged in the digest |
| 10 | Where is the feed served? | A file written by `make calendar`. The chat answers calendar questions from the same function. No gateway endpoint in this slice (amended at build) |
| 11 | How are old drafts handled? | Append-only. A new `make notes` run makes a new draft; the latest wins. Nothing is edited or deleted |

## Requirements

Each one is testable. IDs are never reused.

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-010-R1 | Facts are built from the release's Jira issues (real read) and the seeded PR source; each fact has an id, kind, capped title, status, read time and source label. A failed read drops that source and the draft says so | `services/noter/tests/test_facts.py` |
| SPEC-010-R2 | Jira and pull-request text is flattened, capped and labelled as data before the model reads it; an instruction planted in a title is never followed and never copied into a line | `services/noter/tests/test_injection.py`, `services/agent/tests/test_notes_lookup.py`, `evals/chat/test_chat_evals.py` |
| SPEC-010-R3 | The model's output is validated against a schema (`text`, `cites`) before anything else sees it | `services/noter/tests/test_schema.py` |
| SPEC-010-R4 | The grounding check rejects a line with no cite or a cite outside the fact set | `services/noter/tests/test_grounding.py` |
| SPEC-010-R5 | The grounding check rejects a line carrying a ticket key, version, number, URL or markup not in its cited facts | `services/noter/tests/test_grounding.py` |
| SPEC-010-R6 | A rejected line is replaced by a template line built from its fact, and the draft records how many lines fell back | `services/noter/tests/test_fallback.py` |
| SPEC-010-R7 | One draft makes three renderings (engineering, customer, CAB) from the same fact set; the customer rendering carries no internal key, PR number or `internal` fact | `services/noter/tests/test_audiences.py` |
| SPEC-010-R8 | The CAB summary cites the latest readiness verdict and change for the release, or says there is none | `services/noter/tests/test_audiences.py`, `services/noter/tests/test_notes_run.py` |
| SPEC-010-R9 | Drafts are append-only rows (`release_notes`, `release_note_line`, `release_note_cite`) written only by `thalam_noter`; the agent and every other role cannot write them | `services/shared/tests/test_exact_grants.py`, `services/shared/tests/test_notes_schema.py`, `services/noter/tests/test_notes_run.py` |
| SPEC-010-R10 | The agent and gateway code names no write credential for the notes tables; the chat only reads stored drafts and says when one is missing or stale | `services/agent/tests/test_agent_has_no_write_names.py`, `services/agent/tests/test_notes_lookup.py` |
| SPEC-010-R11 | `make notes COMPONENT=… VERSION=…` makes a draft and exits with a fixed code; `make calendar` writes the feed; both are in the K9 target list | `scripts/dev/test_makefile_targets.py`, `services/noter/tests/test_notes_main.py`, `services/noter/tests/test_feed.py` |
| SPEC-010-R12 | The iCal feed is valid RFC 5545: CRLF, folded lines at 75 octets (never inside a character), escaped text, a UTC `DTSTAMP`, all-day events, stable UIDs, one VEVENT per release in flight, freeze and blackout; a name cannot start a second event | `services/shared/tests/test_ical.py`, `services/noter/tests/test_feed.py` |
| SPEC-010-R13 | The weekly digest lists releases by day, the freezes in the week, and flags a release inside a freeze or blackout | `services/shared/tests/test_digest.py`, `services/noter/tests/test_feed.py` |
| SPEC-010-R14 | The chat answers "show the notes for X" and "what is going out this week?" from stored rows, cites its source, and refuses to invent a draft | `services/agent/tests/test_notes_lookup.py`, `services/agent/tests/test_notes_pick.py`, `evals/chat/test_chat_evals.py` |
| SPEC-010-R15 | `NOTES_MAX_AGE_MINUTES` is a listed setting with a default and a range, and a draft older than it is shown as stale | `services/shared/tests/test_settings_listed.py`, `services/noter/tests/test_freshness.py` |
| SPEC-010-R16 | Contracts (K1, K2, K3, K9), ACR-011 and ADR-0023 record the new tables, role and targets, and `BASELINE.lock` is re-hashed to ARCH-2.8 | `services/shared/tests/test_settings_listed.py`, `scripts/dev/test_makefile_targets.py` |
| SPEC-010-R17 | Evals gain at most three golden questions and one injection case; the wrong-answer allowance stays 2 | `evals/chat/test_chat_evals.py` |
| SPEC-010-R18 | Live proof: a real draft for a sandbox release with real Jira facts, every line cited, and the feed opened in a calendar client | live: `docs/labs/09-release-notes-and-calendar.md` |

## Amended at build (2026-12-17)

What the build found, so the spec matches the code:

1. **The model is local only.** The hosted route allows only the pick (SPEC-004-R4), and `thalam_noter`
   cannot write `model_call`, so the noter asks Ollama and holds no hosted key. Cost is ₹0.
2. **ServiceNow change windows are not in the feed or the digest.** The graph does not store them; only
   the readiness checker reads ServiceNow. The feed has releases in flight, freezes and blackouts. A
   release outside its change window is therefore not flagged here (the readiness gate already blocks it).
3. **Events are all-day**, with a UTC `DTSTAMP`. A release window is a range of days, so a time of day
   would be invented.
4. **The cite pattern also admits a readiness run.** The CAB summary's header cites `check:<run id>`, or
   `check:none` when no run exists, so every stored line still has a source (R4, R8, R9).
5. **The calendar functions live in `thalam_shared`** (`ical.py`, `digest.py`) because the agent answers
   from the same function and may not import a package that holds a write role. The CLI is
   `thalam_noter.feed`; there is no gateway endpoint (question 10).
6. **Jira facts come from `release_item`**, refreshed by one read-only Jira call (`live`); if Jira is
   down the stored copy is used and the draft says `stored`.
7. **A refused line is dropped and every fact no kept line covers gets a template line**, rather than a
   per-line replacement, so a draft is always complete (R6).
8. **Four tables, not three:** `release_fact` holds the seeded pull requests (R1, R9).

## Failure and safety

- **Down or wrong.** If the model or the router is down or capped, every line is a template line and the draft
  says "template only". A grounding failure never publishes a line; it falls back. A failed Jira read drops
  Jira facts and the draft says so rather than looking complete.
- **Noticed.** The draft carries counts: lines, fallbacks, sources used and sources failed. The chat reports
  them. An alert on the fallback rate is a Phase 7 item; here it is a number in the report.
- **Turned off.** Do not run `make notes`. There is no background job and nothing reads a draft on its own.
- **Rule 3 (agent read-only).** The agent role has SELECT on the notes tables only; `thalam_noter` is not
  reachable from agent or gateway code, and a guard test enforces it. Nothing leaves Postgres.
- **Rule 4 (untrusted text).** Titles and commit text are data. The model's output is schema-validated, then
  grounding-checked, then escaped for the output (text, HTML or iCal).
- **Rule 6 (secrets).** Seeded PR data uses fictional repo names. The feed carries no instance URLs or ids.

## Done when

From ROADMAP.md: notes drafted from Jira and merged PRs with every line citing its source (grounding check);
the three audiences; a release calendar with freeze windows, an iCal feed and a weekly digest. Plus R18's
live proof, the lab doc, the ADR, the journal entry and the refreshed dashboard.

## Measured

- **Tests:** shared and script suites green (950 at the last full run before the evals commit, plus noter 78, agent
  and gateway 445); chat evals 22 of 22 (golden 35 questions, injection 16) in 32 min; screen evals 3 of 3.
- **Live (2026-12-17, Lab 09):** `make notes COMPONENT=payments-gw VERSION=3.2.1` stored draft 91: 14 lines,
  3 fell back to templates, 0 rejected, Jira live, pull requests seeded, drafted by the local model, in
  about 44 s. `make calendar` wrote a feed of 10 events that an independent parser (`icalendar`) reads.
- **Defects the live run found:** a still-open issue appeared in the customer notes (fixed and tested); the
  cite pattern had not admitted a readiness run (fixed in migration 0008 before any push).
- **Not proved live:** a calendar client importing the feed (Roshan to do), the web chat asking for notes,
  a model outage on a real run (`test_fallback.py` covers it).
- **Cost:** ₹0; local model only, no hosted call. Hours, pages reviewed and tokens are in the journal.
