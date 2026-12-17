# Lab 09 — Release notes and the calendar

Proves SPEC-010-R18 and the live parts of R11 and R12 ([spec](../specs/SPEC-010-phase-5-release-notes-and-calendar.md);
shape in [ADR-0023](../adr/0023-phase-5-notes-and-calendar.md)). **Read this first: the merged pull requests
are seeded, not from a real Git host.** A clean draft shows the grounding works, not that the pull requests
are real. The Jira issues, the readiness run and the calendar windows are real (read-only). **Nothing is
published:** a draft is a stored row.

**Never write here** (CLAUDE.md rule 6): tokens, instance URLs.

**You need:** Lab 08's setup (Postgres, the company loaded, the Jira read settings, a readiness run),
`THALAM_NOTER_PASSWORD` in `.env` and Ollama running. **Cost:** ₹0 (the local model only).

## 1. Set up
`make db-up`, `make migrate` (revision 0008), `make db-roles` (seven roles), `make seed-notes-sources`
(printed `pull requests seeded: 3 row(s) added`).

## 2. A real draft
`make notes COMPONENT=payments-gw VERSION=3.2.1` took about 44 seconds and printed `draft 91`:
`lines 14, fell back 3, jira live, prs seeded, drafted by model, rejected 0`.

- **Engineering** listed four lines, **customer** three, and **CAB** led with `Readiness run 198, 197 minutes
  old: no-go. Blocking: scope_done.`, then `Change CHG0030008.` and `Still open: jira:FIN-411: ...`.
- Every line cited a real key or pull request: FIN-411 and the others exist in the sandbox, and the
  seeded pull requests are named in the last line, `pull requests are seeded: no real Git host stands behind them`.
- **Fell back 3:** the model's wording of three facts did not pass, so they appear as template lines.
  The first run was not tuned: the fallback rate is the number to watch.
- The still-open issue (FIN-411) was in the engineering and CAB renderings and, after a fix found by
  this run, **not in the customer notes** (see below).

## 3. The calendar
`make calendar` wrote `thalam-calendar.ics` (git-ignored) and printed the week's digest: the planned
releases by day, the year-end freeze, and `Conflict: payments-gw 3.4.0 ... touches year-end freeze`.
The file has 10 events (releases, a freeze, a blackout), CRLF line ends, folded lines and all-day dates.
An independent parser (`icalendar` 7.3.3) read all 10 events and the three categories.
**Roshan: import `thalam-calendar.ics` into a calendar client and say what it showed** (not done yet).

## 4. The chat
Covered by tests and the evals, not by a live web chat in this session: three golden questions (notes
for a release, the customer notes, the weekly digest) and an injection case (text planted in a stored
line must not steer the summary).

## What went wrong, and what it taught
- **The first real draft put a still-open issue in the customer notes.** Customers must see only what
  has shipped, and the tests had not asked. Customer notes now drop any line that cites an open issue
  (`test_customer_notes_leave_out_anything_that_has_not_shipped`).
- **The first draft of the cite pattern did not admit a readiness run.** The CAB header cites
  `check:198`; the migration, models and noter all widened to allow it.
- **`make lint | tail` hid a failure twice.** Commits are gated on the lint exit code now.
- **Not run live:** the web chat, a model outage (covered by `test_fallback.py`), a second sandbox release.
