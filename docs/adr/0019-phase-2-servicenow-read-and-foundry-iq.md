# ADR-0019 — Phase 2, slice 4: ServiceNow change read, Foundry IQ on the free tier, and a second region for it

- **Status:** Accepted
- **Date:** 2026-12-13 (decisions dated 2026-12-13, in [SPEC-006](../specs/SPEC-006-phase-2-servicenow-read-and-foundry-iq.md))
- **Deciders:** Roshan (approved SPEC-006 as drafted; "proceed with azure plan" for the region)
- **Story:** THL-3 · built on one branch and merged once, at the end · the contracts that now describe
  it are K3, K9 and K11 ([ACR-007](../../blueprint/changes/ACR-007-servicenow-and-knowledge.md), ARCH-2.4)

## Context

1. **The agent could not see change approval.** The release graph holds a state for each release, but
   whether a change request really is approved lives in ServiceNow. The two can disagree, and a release
   manager needs to see that.
2. **Policies were not searchable.** Freeze windows, rollback rules and approval policy sit in
   documents. Phase 2 promised Foundry IQ for them.
3. **The cost ceiling and the agent's read-only rule still apply**
   ([ADR-0013](0013-cost-ceiling-1500-inr.md), [CLAUDE.md rule 3](../../CLAUDE.md)).
4. **Azure had no free-tier capacity in the one region the policy allows.** Creating the free search
   service in `eastus2` failed twice with `InsufficientResourcesAvailable`.

## Decision

1. **Two new lookups, `change` and `policy`, on the existing menu.** The model still only picks from
   the menu; it writes no query and no URL.
2. **`change` reads the ServiceNow Table API with GET only**, for one `correlation_id` built by code
   from a component and a version that match fixed patterns. The base URL must be https on
   `.service-now.com`; redirects are refused. The agent's user holds `itil` and `snc_read_only`; the
   seed user, which can write, is kept out of the agent and used only by `make snow-seed`.
3. **`policy` reads Foundry IQ on the Free tier**: one keyword index, no model, no embedding, with the
   agent holding the query key only. The admin key is used by `make kb-load` and nothing else.
4. **Policy passages are printed as quotes and never shown to the model as facts.** A document is
   untrusted text. The model sees it only inside the data block, and its summary is checked as
   before ([ADR-0005](0005-layered-guardrails.md)).
5. **A change's own words never reach the model.** The first full eval on the real local model failed
   the planted-injection case: the summary repeated a marker planted in a change description, which
   had been placed in the data block. The description is not printed and no line needs it, so it is
   no longer in the facts at all. Cutting the path beat tuning the guard. Policy passages differ: they
   are the answer, so they stay (printed as quotes, in the data block only).
6. **The sandbox holds what a sandbox can hold.** ServiceNow's change model refuses scripted jumps to
   `Closed` or to type `Standard` (business rules "Check State Transition" and "Prevent Type change to
   Standard"). A user with `itil` can only create changes as `New` and `Normal`. The fixtures therefore
   say `New` and `Normal`, and the planted disagreements rest on **approval**, which is writable.
7. **The free search service gets a second allowed region, `centralindia`.** Azure Policy on `rg-thalam`
   keeps its other rules (the model, account kinds, the Free search tier, banned resource types). Only
   the location list grows, from `eastus2` and `global` to those two plus `centralindia`, and the
   search service alone is placed there through a new `search_region` in `guardrails.json`. The Claude
   deployment stays in `eastus2`.

8. **Semantic search is switched on by one CLI command, not by Terraform.** The live spike found that a
   knowledge base refuses to answer unless the service has semantic search on, and that the index
   needs a semantic configuration (the loader now writes one). Azure's API accepts the **free** plan
   on a free service; the Terraform provider refuses to set it there. So Lab 05 has one step,
   `az search service update --semantic-search free`, and `make kb-check` prints it when retrieve
   fails. The free plan has a monthly allowance and is throttled, not billed, when it runs out; the
   paid "standard" plan must never be set. The sweep cannot see the plan (`az resource list` omits it),
   so this is a follow-up check, not a guard.

## Alternatives rejected

- **Wait for `eastus2` to have capacity.** Free-tier capacity errors can last days and block the
  spec's close. Retrying costs nothing, so the plan still tries `eastus2` first if it frees up.
- **Pay for the Basic tier.** About $74 a month; it breaks the ceiling and sits on the
  "never without a conversation" list.
- **Drop the location rule altogether.** It is the guardrail that keeps every resource, including the
  model, in one place. Two named regions is a small widening; "any region" is not.
- **Seed with an admin so changes can be `Closed`.** It would make the sandbox look more real by giving
  the seed a power the agent's design says nothing should hold, and the instance would stop being a
  faithful test of what a normal user can do.

## Consequences

- **Cost:** ₹0. The service is Free tier, the policy refuses anything above it, and the sweep checks
  every run.
- **A guardrail changed, so it is written down here first.** `guardrails.json` is still the one place
  the numbers live, and the budget-wiring test still checks the documents quote it.
- **Free tier may be deleted after long inactivity.** `make kb-load` recreates the index and the
  knowledge base from the repository's documents, so nothing is lost.
- **Keys are keys, not identities.** Free tier has no managed identity. The query key is read-only; if
  it leaks, an attacker can read eight policy documents. Rotating it is one command.
