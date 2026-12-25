# ACR-023: a cloud second opinion on injection, and a free Content Safety account (SPEC-024)

| Field | Value |
|---|---|
| Kind | minor; two settings, one Azure resource, one guardrail change |
| Version | ARCH-2.19 -> ARCH-2.20 |
| Affects | K3, K9, K11, `blueprint/BASELINE.lock` |
| Impact | `SHIELD_ENDPOINT` and `SHIELD_KEY` (K3); Azure Policy allows an Azure AI Content Safety account on the free tier F0 only (K11, ADR-0035); one new free Azure resource. No database change, no new role. Cost: 0 |
| Status | approved (Roshan, 2026-12-26, with SPEC-024 and the guardrail choice) |

## Why

The input screen blocked about 92 % of injection questions (finding F-3). A second detector from another
vendor catches different ones. See [SPEC-024](../../docs/specs/SPEC-024-phase-8-screen-gap-and-findings.md)
and [ADR-0035](../../docs/adr/0035-phase-8-content-safety-free-tier-allowed.md).

## Change

**K3:** `SHIELD_ENDPOINT`, `SHIELD_KEY`, read by `thalam_agent/screen/load.py`. Both empty means off.

**K9:** `make shield-record` (one new target; it needs the two settings and writes one file of hashes).

**K11:** the accounts policy rule allows kind `ContentSafety` only on a tier named in `free_account_skus`
(`F0`); any other tier, or none stated, is denied. Both lists live in `guardrails.json`.

## What does not change

Rule 3: the shield classifies text and writes nothing. The Foundry account, the model cap, the brake and
the budgets are as they were. The agent still holds no write path.

## Rollback

Empty the two settings (the screen runs on its local layers alone), delete the account, and optionally
remove the `ContentSafety` kind from the policy.
