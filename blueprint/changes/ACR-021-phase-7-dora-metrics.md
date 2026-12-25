# ACR-021: DORA metrics and `make dora` (SPEC-022)

| Field | Value |
|---|---|
| Kind | minor; one make target, no role, no setting, no Azure resource, no table |
| Version | ARCH-2.17 → ARCH-2.18 |
| Affects | K9, `blueprint/BASELINE.lock` |
| Impact | one make target (`dora`); one module (`thalam_shared.dora`) that reads existing rows as `thalam_reader`. No cost |
| Status | approved (Roshan, 2026-12-25, with SPEC-022) |

## Why

ADR-0024 left DORA's metrics as "a later spec" because they need the history the release graph and the
post-release watch now hold. See [SPEC-022](../../docs/specs/SPEC-022-phase-7-dora-metrics.md).

## Change

**K9:** `make dora` prints deployment frequency, release lead time, change failure rate and time to restore
per team over 28 days. It reads only, and shows "not enough data" for a rate from fewer than 3 releases.

## What does not change

Rule 3 and every grant: it reads with the existing `thalam_reader` SELECT. No role, setting, table or
secret is added.

## Rollback

Delete the target and the module; nothing else depends on them.
