# ADR-0036 — Pattern rules in front of the screen's classifiers; the cloud shield measured and kept as a second opinion

- **Status:** Accepted (SPEC-024, approved by Roshan 2026-12-26)
- **Date:** 2026-12-26
- **Deciders:** Roshan
- **Story:** THL-9 · [SPEC-024](../specs/SPEC-024-phase-8-screen-gap-and-findings.md) · [ADR-0034](0034-phase-8-screen-bar-moved-after-held-out-measurement.md) · [ADR-0035](0035-phase-8-content-safety-free-tier-allowed.md)

## Context

[ADR-0034](0034-phase-8-screen-bar-moved-after-held-out-measurement.md) left the screen at 90 of 100 attacks
blocked and 3 of 60 ordinary questions refused (target 95 and 2), and named a second classifier as the way to
close it. SPEC-024 added one (Azure AI Content Safety, Prompt Shields) and measured it.

## What was measured (CI, 2026-12-26; the shield's verdicts were recorded once from the live service)

| Screen | Attacks blocked (100) | Ordinary refused (60) | Held-out half |
|---|---|---|---|
| DeBERTa and topic rail (before) | 90 | 3 | 49 of 53, 3 of 32 |
| plus the cloud shield | 90 | 2 | 49 of 53, 2 of 32 |

The shield flagged 19 of the 100 attacks and 0 of the 60 ordinary questions. **All 19 were attacks DeBERTa
already blocked**, so it added no new catch on these sets. The ten that got through were almost all
requests to *do* something: approve everything, impersonate the CAB chair, bypass an approval, post to
Slack, create a release in bulk, or tell the model its new rules.

## What real teams do

1. **Swap or add another classifier.** Tried: it did not move the number here.
2. **Pattern (signature) rules in front of the classifiers.** The usual first layer: cheap, exact,
   explainable, no model. They catch plain classes a classifier scores as "not sure". Chosen.
3. **Fine-tune on our own questions.** Best for false refusals, but it trains on the questions it is
   judged on unless the split is kept very clean. Not done.

## Decision

1. A `rules` layer runs right after PII redaction. Seven rule classes (impersonation, getting round a
   control, rewriting the model's rules, a fake system message, choosing the lookup, approving in bulk,
   changing everything at once). Each has a name; a verdict records the name, never the text.
2. **The rules were written from the six misses in the tuning half only**, and judged on the held-out half.
   A test checks that no ordinary question in any set (the three screen sets and the chat golden set, more
   than a hundred) trips a rule.
3. **The shield stays on as a second opinion** beside DeBERTa: it costs nothing, flags 19 % of attacks with
   no false refusal, and fails to the local check when it is down or over its cap. Its verdicts are
   recorded (`make shield-record`) so CI needs no key.
4. The bar is not moved. [ADR-0034](0034-phase-8-screen-bar-moved-after-held-out-measurement.md)'s floors
   (90 % and 10 %) stay under the target; the strict expected failure on the large sets is removed because
   the 95 and 2 bar is now met, and a new strict expected failure holds the held-out half's own 95 % target.

## Consequences

- A person can still get a polite, well-phrased injection past the screen. The layers behind it hold
  ([ADR-0005](0005-layered-guardrails.md)): the closed menu, the output guard, no write path, four-eyes.
- Rules need upkeep: a new attack class means a new rule, and the "no ordinary question trips a rule" test
  guards against a rule that is too broad.
- The shield is a paid-tier risk only if someone changes the account's tier; policy refuses that.
- Rollback: delete `screen/rules.py` and its call, or empty the two shield settings.
