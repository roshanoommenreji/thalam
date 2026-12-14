# Lab 06 — Proposals, one policy and an executor: the first time Thalam changes anything

Proves SPEC-007's live requirements, SPEC-007-R15 and, with them, R3 to R10 and R13
([spec](../specs/SPEC-007-phase-3-proposals-policy-and-executor.md); its shape is
[ADR-0020](../adr/0020-phase-3-proposals-policy-and-executor.md)). Written so a stranger can repeat it
from zero. You will file a release proposal from the chat, see the policy refuse one inside a freeze,
decide a proposal from the terminal, run the executor in dry-run, then (with a go) run it live and
watch one Jira version and one ServiceNow change appear in the sandboxes.

**Never write any of these here** (CLAUDE.md rule 6): your Jira or ServiceNow address, the cloud id,
any token or password, your e-mail address. Evidence below shows `xxxx` where one would be.

**You need:** everything in [Lab 05](05-servicenow-and-foundry-iq.md) (Postgres, the loaded company,
the local model, both sandboxes), plus the two **write accounts** in section 5.

**Cost:** ₹0. OPA is a local binary; nothing new is created in Azure. Time: about 30 minutes, and
20 more for the write accounts.

> **Status of this lab, 2026-12-14.** Sections 1 to 4 were run and their evidence is below. Sections 5
> to 7 (the write accounts, the approved dry-run and the live run) need a person: approving is the
> person's job, and the write accounts need Roshan's sign-in. They are marked **to run**, and the
> spec's R15 stays open until they are run and this lab says so.

## 1. Set up — SPEC-007-R1, R2, R4

```
make db-up
make migrate          # revision 0005: proposal, decision, execution, outcome
make db-roles         # five roles now
make load
make opa-install      # fetches the pinned OPA, checks its SHA-256
make policy-test      # the Rego tests
```

`make db-roles` ends with:

```
roles ready: thalam_loader, thalam_reader, thalam_agent, thalam_approver, thalam_executor
```

`make db-roles` reads two new passwords, `THALAM_APPROVER_PASSWORD` and `THALAM_EXECUTOR_PASSWORD`,
from `.env` (names in `.env.example`; any long random value). The fixture company now has two more
releases of `payments-gw`, `3.3.0` (window 2026-12-15, clear of every freeze) and `3.4.0` (window
2026-12-21, inside the year-end freeze 2026-12-19 to 2027-01-04). Neither has a Jira version or a
change yet, so a proposal has something to create.

## 2. File a proposal from the chat — SPEC-007-R3, R12

```
make chat Q="File a release proposal for payments-gw 3.3.0."
```

```
Facts: Proposal for payments-gw 3.3.0
  proposal 326 filed for payments-gw 3.3.0: a Jira version and a ServiceNow change
  it waits for a person's approval: make decide ID=326 VERDICT=approve
  nothing has been created yet
```

(The proposal number depends on how many your database has used; every number here is a real run's.)
Ask the same again and the answer names the open proposal instead of filing a second one. Leave out
the version, or the component, and the answer asks "Which release?": a proposal acts, so the release
has to be spelled out in the question itself, not guessed by the model or remembered from the thread.

## 3. The policy refuses a release inside a freeze — SPEC-007-R4

```
make chat Q="Propose the release of payments-gw 3.4.0."
```

```
Facts: Proposal for payments-gw 3.4.0
  proposal 327 was refused by policy: the release is inside a freeze or blackout window
  it cannot be approved
  nothing has been created
```

The row is filed as `refused` and nothing can approve it: `make decide` on it is refused, and a
CHECK in the table makes `policy_class = 'never'` and `status = 'refused'` the same thing.

## 4. See what is waiting — SPEC-007-R6

```
make proposals
```

```
 326  open               payments-gw 3.3.0 · policy ask · by xxxx · 5 min ago
```

`make proposals ALL=1` lists recent ones with their decision and outcome. It prints names from our own
vocabulary and the validated release, never outside text.

## 5. The write accounts — to run (SPEC-007-R9, R15)

The executor is the only thing that holds write credentials, and it uses its **own** accounts, apart
from the read ones.

**ServiceNow.** Create `thalam.write`, **web-service-only**, role `itil` and nothing else (the same way
as in [Lab 05](05-servicenow-and-foundry-iq.md) section 2, password set in the background script
console). Put it in `.env` as `SERVICENOW_WRITE_USER` and `SERVICENOW_WRITE_PASSWORD`.

**Jira.** Create a separate bot account on the sandbox site, give it access to **one** sandbox project
only, with the right to create versions, and make a **scoped** API token for it with only the scopes
for reading the project and writing versions. Put `JIRA_WRITE_EMAIL`, `JIRA_WRITE_PROJECT` (the project
key) and `JIRA_WRITE_TOKEN` in `.env`. The executor calls Jira through `api.atlassian.com` with the same
`JIRA_SANDBOX_CLOUD_ID` as the read side.

Then:

```
make sandboxes
```

Two new lines appear once those settings are real, and are skipped while they are placeholders. Both
only read (GET): they prove the bot can sign in and see its project, and the ServiceNow user can read
`change_request`.

```
PASS  SPEC-007 jira write bot: sees its project  (HTTP 200)
PASS  SPEC-007 servicenow write user: reads change_request  (HTTP 200)
```

## 6. Decide, then a dry run — to run (SPEC-007-R6, R7, R8)

A person decides. Claude does not approve proposals, and the executor only acts on one a different
database role approved.

```
make decide ID=326 VERDICT=approve REASON="scope checked"
make executor
```

`make executor` starts in dry-run and says so first:

```
executor: dry-run mode (nothing is sent anywhere)
```

Then it prints one line per step. Look in Postgres, as `thalam_reader`, and each step has an
`execution` row with result `would_do`, **no outcome row** (the proposal is still open, so a later
live pass still acts on it), and no new version in Jira and no new change in ServiceNow. Deny a
different proposal and run the executor: it writes a `denied` outcome and calls nothing.

## 7. The live run — to run, with Roshan's go (SPEC-007-R9, R10, R15)

```
make executor-live
```

This is the first write. It asks first (it is on the `ask` list in `.claude/settings.json`), and
nobody runs it without saying so. Expected: step 1 `done`, step 2 `done`, an outcome of `done`; in the
Jira sandbox a version named `3.3.0` in the project; in ServiceNow one change request whose
`correlation_id` is `payments-gw@3.3.0`. Run it again and both steps are `already_done` and nothing
changes. Then check the **agent's** role cannot write anything but a proposal (`make test` has
`test_exact_grants.py` for the exact list, and a hand-run `INSERT` into `decision` as `thalam_agent` is
refused with "permission denied").

**Clean-up by hand.** The sandboxes cannot delete what the executor made. Delete the Jira version in
the project's releases page, and the change request in ServiceNow, before running the proof again
(or use a release that does not exist yet; adding one to `evals/company/releases/payments-gw.yaml`
and running `make load` is enough).

## What went wrong on the way, and what it taught

- **The first Rego rule failed open.** `not input.step in known_steps` is *undefined*, not true, when
  `step` is missing, so an empty input looked allowed. The Rego tests caught it. The rules now ask for
  positive readability, and the Python side turns a missing or broken `opa` into `never`. In Rego, "not
  X" on something absent is not "X is false".
- **The agent had to read `proposal`.** The draft said insert-only. Finding an open duplicate needs a
  `SELECT`; it got that one grant and still cannot see a decision.
- **The answer told people to run a command that did not exist.** The first chat answer said
  `make decide 326 approve`; the real arguments are `ID=` and `VERDICT=`. Found by running the lab,
  not by a test, and now pinned by one.
- **A fixture change moved four tests.** Two new in-flight releases changed the release order, the
  graph's counts and the "every release has a Jira version" rule. Fixture changes ripple; the
  expected numbers live in tests on purpose.
- **Sandbox sessions expire.** The ServiceNow and Atlassian sign-ins had both lapsed, and both ask for
  a password or code, so the write accounts are a person's step.

## Troubleshooting

| You see | It means |
|---|---|
| `make executor` prints `set JIRA_WRITE_TOKEN in .env` | live mode, and a write setting is missing or a placeholder |
| `executor: dry-run mode` and nothing else | no approved, unexpired proposal is waiting |
| A step records `failed` with `unauthorized` | the write token or user is wrong or lacks the right |
| A proposal's outcome is `expired` | four hours passed since it was filed (`PROPOSAL_EXPIRY_MINUTES`) |
| `Which release?` from the chat | the component and the version must both be in the question |
