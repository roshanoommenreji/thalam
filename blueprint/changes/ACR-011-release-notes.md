# ACR-011: release notes and the calendar, four tables, a seventh role and three targets (SPEC-010)

| Field | Value |
|---|---|
| Kind | minor (additive), but it **widens K2**, so it is high risk and reviewed as such |
| Version | ARCH-2.7 → ARCH-2.8 |
| Affects | K1, K2, K3, K9, `docs/architecture/architecture.toml`, `blueprint/BASELINE.lock` |
| Impact | Four append-only tables, one new database role, one new setting and one new password name, three new make targets. No existing table, grant or command changes behaviour |
| Status | approved (Roshan approved SPEC-010 on 2026-12-17, as written, including this K2 widening); applied to the contracts and the lock on 2026-12-17, in SPEC-010's Task 9 |

## Why

Release notes are written by hand the night before, three times, from memory: for engineers, for
customers and for the CAB. A note that cannot be traced to a ticket or a pull request is a guess, and a
model that is asked to write one will happily invent a plausible line. The notes generator keeps the model
on a short leash: every line must cite the facts it came from, and code decides whether to believe it.
CLAUDE.md rule 3 still holds: nothing here lets the agent write, and nothing is published.

## Change

1. **K1:** migration `0008` makes `release_fact`, `release_notes`, `release_note_line` and
   `release_note_cite` (all append-only). The cite table's pattern admits a Jira issue, a pull request or a
   readiness run (`check:198`, or `check:none` when there is none), so a line with no cite cannot be
   stored. No existing table changes. Twenty-one tables.
2. **K2, the widening:**
   - A seventh role, `thalam_noter`: `SELECT` on the graph, `release_fact`, `check_run` and
     `check_result`; `SELECT` and `INSERT` on the three notes tables; nothing else. It cannot read a
     proposal, a decision, an execution, an outcome, the audit trail or the evidence.
   - `thalam_agent` gains `SELECT` on the three notes tables. `thalam_loader` gains `SELECT` and `INSERT`
     on `release_fact` and no sequence grants on the four new tables.
   - No role may `UPDATE`, `DELETE` or `TRUNCATE` any of the four.
3. **K3:** `NOTES_MAX_AGE_MINUTES` (5 to 10080, default 1440) and `THALAM_NOTER_PASSWORD`.
4. **K9:** `seed-notes-sources`, `notes` and `calendar`, making 46. None is on the `ask` list: `notes`
   reads Jira read-only and the local model and writes only its own three tables, `calendar` writes one
   git-ignored file, and `seed-notes-sources` writes only the seeded table.
5. **Architecture:** a `noter` component, its edges and a `flow-notes` flow in
   `docs/architecture/architecture.toml`; the table count and the role count in the blueprint documents.

## What does not change

- **Rule 3.** The agent's role has `SELECT` on three new tables and no write on them. The chat cannot make
  a draft; a test fails if agent or gateway code names the noter's role or an insert into its tables. The
  noter holds no Jira, ServiceNow, Slack or hosted-model setting (a test scans its source). Nothing leaves
  Postgres.
- **Rule 4.** Jira and pull-request text is flattened, capped and labelled before the model reads it; the
  model's reply is schema-validated, then grounding-checked; a stored line reaches the chat as a quote.
- **The hosted-model rule.** Only the pick may use the hosted model (SPEC-004-R4). The noter asks the local
  model only, so it needs no hosted key and no `model_call` write.
- The cost ceiling and every number in `guardrails.json`. No Azure resource is added.
- K4 to K8, K10, K11.

## Alternatives considered

- **Let a second model judge the first.** A judge can be argued with by the same text it judges, and it
  costs a call. The grounding check is a handful of regular expressions and a set difference: the same
  line always gets the same answer.
- **Publish to Confluence now.** That needs a proposal kind, an approval and an executor step, and a
  sandbox page to prove it. The drafts are stored first so they can be reviewed; publishing is a later slice.
- **Read real pull requests from GitHub.** The repository's own pull requests are about Thalam, not about
  the fixture company's releases. Seeded rows behind an interface are honest and a real adapter replaces
  them without touching the notes code.
- **Put the calendar functions in the noter package.** The chat answers calendar questions from the same
  function, and the agent may not import a package that holds a write role. They live in `thalam_shared`.

## Migration

`make migrate` (revision `0008`), then `make db-roles` (the new role and grants), then
`make seed-notes-sources`.

## Rollback

`alembic downgrade 0007` drops the four tables (it loses every stored draft, which is the honest outcome:
drafts can be made again). Stop running `make notes`; nothing else reads the tables except the chat, which
says "no notes draft exists" when there are none.
