# ADR-0024: Phase 6, a post-release watch where code decides and a person closes

- **Status:** Accepted
- **Date:** 2026-12-18 (decisions dated 2026-12-18, in [SPEC-011](../specs/SPEC-011-phase-6-post-release-watch.md))
- **Deciders:** Roshan (approved SPEC-011 as written, including the freeze exemption in question 8)
- **Story:** THL-7 · the contracts that describe it are K1, K2, K3 and K9
  ([ACR-012](../../blueprint/changes/ACR-012-post-release-watch.md), ARCH-2.9)

## Context

1. A release is not finished when it is deployed, and "it looked fine" is not a record.
2. There is no CD and no production here. Whatever stands in for them must say so.
3. [CLAUDE.md rule 3](../../CLAUDE.md) holds: the agent never writes, and a close is a write.
4. The cost ceiling holds ([ADR-0013](0013-cost-ceiling-1500-inr.md)).

## Decision

1. **Local Prometheus and a fake service.** Real queries over real time series, on the laptop, at ₹0.
   `make deploy` stands in for CD.
2. **Code decides.** Four fixed thresholds, comparing a window before the deployment with one after.
   No model reads a metric or gives a verdict. A missing or thin reading is `unknown`, which files
   nothing.
3. **Its own role.** `thalam_watcher` appends runs and files the proposal; it holds no write
   credential for any outside system.
4. **Close records only.** Healthy releases the Jira version and closes the change as successful.
   Degraded closes it with issues and records a recommendation to roll back.
5. **A freeze does not block a close.** A freeze stops new changes to production. Refusing to close
   the records of one already there would leave them wrong for two weeks, over the year-end.
6. **The bot closes a change, it does not approve one.** The sandbox showed the write user can create
   a change but is refused any update through the Table API, and the Change Management API refuses a
   jump from New. So a person advances the change to Implement or Review, and the executor closes it
   through that API. Widening the account to walk the whole model would let it approve its own work.
7. **The change is closed before the version is released.** It is the step most likely to be refused,
   and then nothing has happened.
8. **DORA metrics are a later spec.** They need history that only this records.

## Consequences

- The executor gains its first write on the release graph: appending `released`.
- A close can wait on a person twice: approval in Slack and advancing the change.
- Fixed thresholds will be wrong for some service. Per-service values are a later change, with data.
- Closing a change that is in Review through the Change Management API is proven by the live run
  (Lab 10), not by the spike.
