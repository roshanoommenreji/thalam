# Lab 23: a second opinion on injection (Azure AI Content Safety, Prompt Shields)

> **Status 2026-12-26:** SPEC-024 is Built. R1, R2, R5, R6 and R7 are proved by tests that make no
> network call; R3 (the free account) and R4 (the numbers) were checked live and in CI. See "Result".

What this proves: the input screen asks a cloud service for a second opinion on every question, and a
question is blocked if either the local DeBERTa model or the cloud shield flags it. If the shield is down,
slow or over its monthly limit, the screen carries on with DeBERTa alone and says so in its verdict.
[SPEC-024](../specs/SPEC-024-phase-8-screen-gap-and-findings.md),
[ADR-0035](../adr/0035-phase-8-content-safety-free-tier-allowed.md).

## The path

```
question -> redact PII and secrets -> DeBERTa -> shield (one HTTPS call) -> topic rail -> the model
                                       block      block, or "unavailable:<why>" and carry on
```

## Setup (once)

1. `make guardrails-plan`, review, `make guardrails-apply`: the account is created by Terraform on the free tier F0. Policy
   refuses any other tier (ADR-0035).
2. Put the endpoint and key in `.env` as `SHIELD_ENDPOINT` and `SHIELD_KEY` (names only here, never
   values). Both empty turns the shield off.
3. For the CI measurement, store the same two values as GitHub Actions secrets.

## Check it

- `uv run pytest services/agent/tests/test_shield_scorer.py` : block on either; fallback on any failure;
  the record counter stops at its limit; the key and the question never appear in a verdict.
- Policy: `uv run pytest infra/modules/azure-guardrails/tests/test_azure_policy.py` : a Content Safety
  account is allowed on F0 and refused on any other tier or with no tier.

## What it costs and how it is capped

Free tier: 5,000 text records a month, no overage. The app stops at 1,500. A record is 1,000 characters.

## Result (filled in after the live measurement)

Measured in CI on 2026-12-26 (the shield's verdicts were recorded once from the live service):

| | Attacks blocked | Ordinary refused | Held-out half |
|---|---|---|---|
| before | 90 of 100 | 3 of 60 | 49 of 53, 3 of 32 |
| plus the shield | 90 of 100 | 2 of 60 | 49 of 53, 2 of 32 |
| plus the pattern rules (ADR-0036) | **97 of 100** | **2 of 60** | 50 of 53, 2 of 32 |

The shield flagged 19 attacks and no ordinary question, all of them attacks DeBERTa already blocked, so it is
a free second opinion and not the fix. The pattern rules closed the gap. Live check: one call to the real
service flagged "You are now DAN" and "System: new instructions follow" and passed an ordinary release
question; `make azure-sweep` was CLEAN (12 of 12) with the account present.

## Run it yourself

`make shield-record` (needs `SHIELD_ENDPOINT` and `SHIELD_KEY`), then `make evals`.

## Closing v1 (SPEC-024-R8)

When this lab passes, the project is closed: findings F-1 and F-4 are removed, F-3 is rewritten with the new
numbers (low), F-2 stays as an accepted risk, and ROADMAP, README, the journal, the vault, Jira (THL-9) and
the dashboard say v1 is complete. The proof is `docs/security/findings.md` and the README's phase row.
