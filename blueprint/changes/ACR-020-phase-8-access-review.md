# ACR-020: the access review and `make access-review` (SPEC-020)

| Field | Value |
|---|---|
| Kind | minor; one make target, no role, no setting, no Azure resource |
| Version | ARCH-2.16 → ARCH-2.17 |
| Affects | K9, `blueprint/BASELINE.lock` |
| Impact | one make target (`access-review`); one document (`docs/security/access-review.md`) that tests keep equal to the code. No cost |
| Status | approved (Roshan, 2026-12-25, with SPEC-020) |

## Why

Nothing listed every role, secret and Azure assignment in one place, so nothing could say what ends
soon. See [SPEC-020](../../docs/specs/SPEC-020-phase-8-access-review.md).

## Change

**K9:** `make access-review` reads the review and prints what ends within 14 days and what has no end
date. It reads files only and exits 0.

## What does not change

Rule 3 and every grant: the review reads `db-roles.sql`, it does not change it. No role, setting or
secret is added.

## Rollback

Delete the target, the module and the review; nothing else depends on them.
