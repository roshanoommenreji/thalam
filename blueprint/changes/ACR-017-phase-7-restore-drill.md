# ACR-017: save the database before the VM is deleted, and restore it (SPEC-016)

| Field | Value |
|---|---|
| Kind | minor; one target added, one made safer, none removed |
| Version | ARCH-2.13 → ARCH-2.14 |
| Affects | K3, K9, `blueprint/BASELINE.lock` |
| Impact | `make staging-down` now saves the database to the laptop first and refuses to delete when the save fails. One new target, one new setting. No table, role, grant or Azure resource changes |
| Status | approved (Roshan approved SPEC-016 on 2026-12-21) |

## Why

Slice 3c of Phase 7: a VM is deleted after every session, so what it learned is lost unless a person
can save it and put it back, and know the copy is whole.

## Change

1. **K9:** `staging-down` dumps first (`FLAGS=--no-dump` skips); new target `staging-restore`, making 63.
2. **K3:** `STAGING_BACKUP_DIR`.

## What does not change

Rule 3: the dump and the restore run inside the database container as its own admin role; the agent's
read-only role is not used and not changed. Cost guardrails, the brake and the one-VM rule. The dump
folder is git-ignored and never committed (CLAUDE.md rule 6).

## Rollback

`make staging-down FLAGS=--no-dump` is the old behaviour. Revert the change to remove it.
