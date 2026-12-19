# ACR-015: `staging-up` also requires a verified image (SPEC-014)

| Field | Value |
|---|---|
| Kind | minor; adds a gate, removes none |
| Version | ARCH-2.11 → ARCH-2.12 |
| Affects | K9, `blueprint/BASELINE.lock` |
| Impact | The image build scans, signs and records; `staging-up` refuses an unverified digest. No table, role, setting or Azure resource changes |
| Status | approved (Roshan approved SPEC-014 on 2026-12-19) |

## Why

Slice 3a of Phase 7. See
[ADR-0027](../../docs/adr/0027-phase-7-signed-image-checked-before-the-vm.md).

## Change

1. **K9:** `staging-up` creates the VM only if every guardrail holds and the image's build record
   verifies.

## What does not change

Rule 3, the cost guardrails, the brake. No new make target.

## Rollback

Revert the change to `staging.py`; published signatures stay and harm nothing.
