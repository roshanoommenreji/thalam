# ADR-0035 — A free-tier Content Safety account is allowed beside the Foundry account

- **Status:** Accepted (with SPEC-024, approved by Roshan 2026-12-26; guardrail change confirmed by Roshan the same day)
- **Date:** 2026-12-26
- **Deciders:** Roshan
- **Story:** THL-9 · [SPEC-024](../specs/SPEC-024-phase-8-screen-gap-and-findings.md) · [ADR-0014](0014-azure-cost-guardrails.md) · [ADR-0034](0034-phase-8-screen-bar-moved-after-held-out-measurement.md)

## Context

[ADR-0014](0014-azure-cost-guardrails.md) holds `rg-thalam` to one kind of Cognitive Services account,
Foundry (`AIServices`). The input screen misses about 8 in 100 injection questions (finding F-3). The fix
SPEC-024 chose is a second, cloud-hosted detector: Azure AI Content Safety *Prompt Shields*. Its free tier
(F0, 5,000 text records a month, no overage) exists only on a `ContentSafety` account, which the policy
refuses today.

## What real teams do

1. **Allow the kind and pin its tier.** The usual fix: the policy names the kind and the one tier allowed.
2. **Use the multi-service Foundry account.** No policy change, but it has no free tier, so every call bills.
3. **Exempt the resource from the policy.** Fast, and it leaves a hole. Rejected: an exemption is how a
   guardrail quietly stops guarding.

## Decision

1. `allowed_account_kinds` becomes `AIServices` and `ContentSafety`.
2. The same policy rule gains two parameters, `free_only_kinds` (`ContentSafety`) and `free_account_skus`
   (`F0`): a `ContentSafety` account on any other tier, or with no tier stated, is **denied**. Both lists
   live in `guardrails.json`; the rule holds no number.
3. Terraform creates one account on F0, named from the Foundry name, so no new setting holds a name. The
   key goes in `.env` and as a CI secret; never in git.
4. The app stops at 1,500 records a month, a third of the cap, so evals and chat cannot empty it.
5. **No other guardrail changes.** The Foundry account, the model cap, the brake, the budgets and the
   other four rules are as they were. A paid Content Safety tier needs a new ADR.

## Consequences

- The set of things that can exist in `rg-thalam` grows by one free resource. It cannot bill: the policy
  refuses a paid tier before it exists, and the service stops itself at the free cap.
- Prompt text (after PII and secrets are redacted) goes to this account, in the same tenant and region.
- The key is a new secret: it joins the access review with a real end date or a "does not expire" note.
- Rollback: set the shield settings empty (the screen runs on its local layers alone), then delete the
  account. The policy change can stay; it only allows a free account.
