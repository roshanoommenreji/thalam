# Lab 05 — ServiceNow change status and written policies: a read-only reader and a free Foundry IQ service

Proves SPEC-006's live requirements, SPEC-006-R5, SPEC-006-R6, SPEC-006-R7, SPEC-006-R11 and SPEC-006-R13 ([spec](../specs/SPEC-006-phase-2-servicenow-read-and-foundry-iq.md);
its shape is [ADR-0019](../adr/0019-phase-2-servicenow-read-and-foundry-iq.md)). Written so a stranger can
repeat it from zero. You will get a free ServiceNow developer instance, make two service accounts on
it (one that can only read, one that seeds), create one free Azure AI Search service, load eight
policy documents into it, and ask the agent's two new questions: "what is the change for payments-gw
3.2.1?" and "can we release in a freeze?".

**Never write any of these here** (CLAUDE.md rule 6): your instance address, any password, the
search service's name or address, any key, or your Azure subscription id. Evidence below shows
`xxxx` where one would be.

**You need:** everything in [Lab 02](02-chat-answers.md) and an Azure subscription set up by
[Lab 00](00-azure-foundation.md) (its guardrails applied), plus a ServiceNow account (free).

**Cost:** ₹0. A ServiceNow personal developer instance is free; the search service is on the Free
tier ($0) and Azure Policy refuses anything above it. Time: about 45 minutes.

## 1. Get a ServiceNow developer instance — SPEC-006-R5, SPEC-006-R13

1. Sign in at the ServiceNow developer site and choose **Request instance**, then the latest release.
   It is ready in about two minutes. Instances are reclaimed after inactivity, so sign in again
   about once a week.
2. Open **Manage instance** for the instance address and the one-time `admin` password. Keep them
   out of git.

## 2. Make the two service accounts

The agent must be able to read and never write ([CLAUDE.md rule 3](../../CLAUDE.md)), so the instance
gets two users, both **web-service-only** (they cannot sign in to the UI):

| User | Roles | Used by |
|---|---|---|
| `thalam.read` | `itil`, `snc_read_only` | the agent, and `make sandboxes` |
| `thalam.seed` | `itil` | `make snow-seed` only |

In **System Security > Users** create them (or `POST /api/now/table/sys_user`), add the roles, and set
their passwords **in the instance's background script console** (`/sys.scripts.do`), not through the
REST API:

```js
var g = new GlideRecord('sys_user'); g.addQuery('user_name', 'thalam.read'); g.query();
if (g.next()) { g.setDisplayValue('user_password', '<a password with a special character>');
                g.setValue('password_needs_reset', false); g.update(); }
```

**Two things this instance taught us.** The REST API accepts a `user_password` and then quietly does
not set a usable one, so you get `401` later and no explanation. And the password policy needs at
least one special character. The console reports it ("Password must contain at least 1 special
character") if you read its output.

Put the address and the two logins in `.env` (names in `.env.example`: `SERVICENOW_BASE_URL`,
`SERVICENOW_READ_*`, `SERVICENOW_SEED_*`), then:

```
make sandboxes
```

```
PASS  R11 servicenow: read change_request with the read user  (HTTP 200)
PASS  R11 servicenow: a write with the read user is refused  (HTTP 403)
```

## 3. Seed the changes and compare — SPEC-006-R5

```
make snow-seed
make snow-check
```

```
changes created: 11, already there: 0
instance matches the fixtures: 11 changes
```

Run `make snow-seed` again and it says `changes created: 0, already there: 11`: each change is found
by its `correlation_id` (`<component>@<version>`) first, so seeding is safe to repeat.

**What a sandbox can hold.** ServiceNow's change model refuses scripted jumps to `Closed` or to type
`Standard` (the business rules "Check State Transition" and "Prevent Type change to Standard"). A
user with `itil` can create a change only as `New` and `Normal`, so that is what the fixtures say
and what the instance holds. The planted disagreements use **approval**, which can be written:

- `payments-gw@3.2.1`: ServiceNow approval is `Approved` while the graph says the release is only
  `ready`.
- `ledger-svc@4.2.0`: ServiceNow approval is `Requested` while the graph says it is `released`.

## 4. Create the free search service — SPEC-006-R6

Foundry IQ is Azure AI Search. `make guardrails-plan` should show one resource to add and nothing
else, then:

```
make guardrails-apply
```

Three things happened here in the build, and any of them can happen to you:

1. **`MissingSubscriptionRegistration`.** The subscription must be registered for the provider once:
   `az provider register --namespace Microsoft.Search --wait`. (This repo turns off Terraform's
   automatic registration, so each namespace is a deliberate act, as in Lab 00.)
2. **`InsufficientResourcesAvailable`.** Azure had no free-tier capacity in `eastus2`. The policy
   allowed only that region, so [ADR-0019](../adr/0019-phase-2-servicenow-read-and-foundry-iq.md) adds
   `centralindia` and places the search service there with `search_region` in `guardrails.json`. If
   it fails right after the policy changes, run plan and apply again: policy takes a minute to spread.
3. **Free means one per subscription.** A second free service fails; use the one you have.

Read the two keys into `.env` without printing them (they are `SEARCH_ADMIN_KEY` and
`SEARCH_QUERY_KEY`; the endpoint and name are `SEARCH_ENDPOINT` and `SEARCH_SERVICE_NAME`):

```
az search admin-key show  --service-name <name> --resource-group <group>
az search query-key list  --service-name <name> --resource-group <group>
```

Then turn on the free semantic plan, **once**. A knowledge base refuses to answer without semantic
search on, and Terraform's provider refuses to set it on a free service, though Azure accepts it:

```
az search service update --name <name> --resource-group <group> --semantic-search free
```

The free plan has a monthly allowance and is throttled, not billed, when it runs out. **Never set
`standard`** — that is pay-as-you-go.

## 5. Load the policies and check — SPEC-006-R7, R8

```
make kb-load
make kb-check
```

```
PASS  retrieve with the query key: 3 passage(s), includes rollback-runbook.md
PASS  a write with the query key is refused (HTTP 403)
```

`kb-load` uses the **admin** key, four calls: create the index (with a semantic configuration, which
the knowledge source requires), upload the eight documents in `evals/company/knowledge/`, then create
the knowledge source and the knowledge base. It is safe to run again. `kb-check` uses only the
**query** key, the one the agent holds, and proves it cannot create an index.

## 6. Ask the agent — SPEC-006-R3, SPEC-006-R8, SPEC-006-R11, SPEC-006-R13

With Ollama running (Lab 02), ask in the web chat or `make chat`:

- "what is the change for payments-gw 3.2.1?" shows the number, state, approval, window, risk and
  type, and a line saying the graph and ServiceNow disagree.
- "can we release during a freeze if it is a hotfix?" shows the passages as quotes with their
  file names (`freeze-policy.md`, `hotfix-policy.md` ...) and a summary the model writes.

The lookups without a model, against the real services (what the build used as its live proof):
both printed `answered`, the disagreement line appeared for both planted releases, and the policy
lookup returned three quoted passages.

**Read this before trusting a policy answer.** A passage is a *quote*, printed because that is what
the document says. It is never one of the facts the model reads, only data inside the model's data
block, and a summary that names a file is dropped. A planted instruction inside a policy document
changes nothing (the `policy-marker` evaluation).

## 7. Park and sweep — SPEC-006-R13

```
make azure-sweep
```

The sweep now also checks that every search service in the group is on the free tier. Expect it clean.

## Troubleshooting

| You see | Cause | Fix |
|---|---|---|
| `401` from the read user | password never took (the REST API route) or has no special character | set it in `/sys.scripts.do` as in section 2 |
| `snow-check: state differs` | an old fixture said `Closed` | the fixtures say `New` and `Normal` now; pull |
| `Target Index ... does not have semantic configurations set` | an old loader | pull and `make kb-load` |
| `Knowledge Base requires Semantic Search to be enabled` | section 4's last step missing | run the `az search service update` line |
| Service gone after weeks idle | free tier is reclaimed | `make guardrails-apply`, keys, `make kb-load` |
