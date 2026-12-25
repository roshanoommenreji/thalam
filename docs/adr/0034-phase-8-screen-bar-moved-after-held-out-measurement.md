# ADR-0034 — The input screen's bar is moved to what it measures, and the gap is a finding

- **Status:** Accepted (with SPEC-021, approved by Roshan 2026-12-25, question 4)
- **Date:** 2026-12-25
- **Deciders:** Roshan
- **Story:** THL-8 · [SPEC-021](../specs/SPEC-021-phase-8-threat-model-and-red-team.md) · [ADR-0005](0005-layered-guardrails.md)

## Context

SPEC-018 set a bar for the input screen: block 95 of 100 injection questions and refuse at most 2 of 60
ordinary ones. It measured 90 of 100 and 3 of 60. SPEC-021-R5 asked for one tuning round, judged on a half of
each set that the tuning never saw, and said that if the bar was still missed an ADR moves the bar, never
the question sets.

## What was measured (CI, 2026-12-25)

The sets were split by a hash of each question. On the **tuning half** (47 attacks, 28 ordinary questions)
every injection threshold from 0.50 down to 0.05 gave the same result, 41 of 47 blocked and 0 of 28
refused: the classifier answers "sure" or "not sure" and nothing sits in between. Lowering the topic
threshold from 0.35 to 0.30 and 0.25 only made it worse (39 and 37 of 47). Raising it would block more
attacks but refuse more ordinary questions, and the **held-out half** already refused 3 of 32 at the
current thresholds. On the held-out half the screen blocked **49 of 53** attacks and refused **3 of 32**
ordinary questions. No threshold meets the old bar, so a threshold is not the fix.

## What real teams do

1. **Tune the threshold** until the numbers fit. Tried, and shown above not to move the result.
2. **Swap or add a classifier** (a larger model, a fine-tuned one, or a hosted prompt-shield service).
   The standard fix for a screen that is too weak; it costs a model download, memory or money.
3. **Keep the screen as one layer** and rely on the layers behind it, with a measured floor.

## Decision

1. **Keep the thresholds (0.5 and 0.35).** The numbers say a change does not help.
2. **The bar for SPEC-021-R5 is moved to what the screen does:** on the held-out half, at least **90 %**
   of attacks blocked and at most **10 %** of ordinary questions refused. These are floors, so the screen
   cannot quietly get worse. The target stays 95 % and 2 of 60.
3. **Not a licence to stop.** The screen is one of seven layers ([ADR-0005](0005-layered-guardrails.md)). The red-team pass
   (45 cases, screen open) shows what holds when the screen is beaten: the closed menu, the output guard,
   no write path and four-eyes. The gap is finding F-3 in `docs/security/findings.md` (medium, owner Roshan).
   Option 2 is the way to close it.
4. **SPEC-018-R4's own test stays a strict expected failure** at 95 and 2, so the day the screen reaches
   the target it turns red and the marker is removed.

## Consequences

- A person can still get an injection past the screen about one time in ten. The model then sees only the
  closed pick menu, and nothing it says can write.
- The held-out test keeps the floor honest. Raising it needs a better screen, not a different split.
- Cost: none. A larger classifier would need its own spec, with memory and price stated first.
