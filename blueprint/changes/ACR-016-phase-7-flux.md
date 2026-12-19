# ACR-016: Flux installs the app, and git names the image (SPEC-015)

| Field | Value |
|---|---|
| Kind | minor; moves a setting into git and adds a gate, removes none |
| Version | ARCH-2.12 → ARCH-2.13 |
| Affects | K3, K9, `blueprint/BASELINE.lock` |
| Impact | `STAGING_IMAGE_DIGEST` is no longer a setting: `deploy/apps/staging/release.yaml` on `main` names the image. The VM boot installs Flux instead of applying a rendered chart. No table, role or Azure resource changes |
| Status | approved (Roshan approved SPEC-015 on 2026-12-19) |

## Why

Slice 3b of Phase 7: what runs is what git says, and promotion is a reviewed change to git.

## Change

1. **K3:** `STAGING_IMAGE_DIGEST` is removed.
2. **K9:** `staging-up` verifies the digest named on `origin/main`, not one from `.env`.
3. **K9:** new target `staging-verify`; it reads the VM and writes a pass record, nothing else.
4. **K9:** new target `promote`; it pushes a branch and opens a pull request, and never merges.
5. **K9:** new target `prod-up`, billed like `staging-up`, each with its own go. The VM gets a
   `cluster` tag; neither target replaces a VM of the other environment, and `staging-live` refuses
   on prod.

## What does not change

Rule 3, the cost guardrails, the brake, the signature check before the VM is created.

## Rollback

Revert the change to `staging.py`, `boot.py` and the module; the VM is per session, so the next
boot is the old one.
