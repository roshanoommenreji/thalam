# ADR-0026 — Write tokens on the session VM, only for a live session

- **Status:** Accepted (with SPEC-013, approved by Roshan 2026-12-19)
- **Date:** 2026-12-19
- **Deciders:** Roshan
- **Story:** THL-8 · amends [ADR-0025](0025-phase-7-one-vm-and-its-brake.md) · [SPEC-013](../specs/SPEC-013-phase-7-full-loop-on-the-vm.md)

## Context

SPEC-012 kept every write credential off Azure: the VM held only what the web chat and the database
need. Slice 2 runs the approver and the executor there, and the live proof needs the executor to
write to the Jira and ServiceNow sandboxes.

## Decision

1. **Five settings can write**, and they have their own list
   (`infra/modules/staging-vm/write-secrets.json`): the Jira write email, project and token, and the
   ServiceNow write user and password.
2. **They are in Key Vault only for a live session.** `make staging-live` copies them in, makes the
   executor's write secret on the VM and switches it to `live`. `make staging-dry` switches it back,
   deletes that secret and deletes the vault entries. `vault-push`, `staging-up` and the boot script
   never read the list, and the sweep fails while an entry is still in the vault.
3. **Only the executor's pod is given them.** `agent` and the gateway stay read-only
   (CLAUDE.md rule 3).
4. **The executor starts in `dry-run`** on every boot. No file in git can make it live.
5. **The approver's Slack tokens go to the vault with the ordinary settings.** They post cards and
   read clicks; they cannot write to a release system.

## What this does not protect against

The pods are separated by Kubernetes Secrets, not by the vault: the VM's identity may read the whole
vault, so anyone with root on the VM can read what is in it, the write tokens included, while they
are there. What limits that: one inbound port, SSH by key from one address (SPEC-012-R7); pods cannot
reach the identity endpoint (SPEC-012-R9); the entries exist only during a live session; the tokens
reach sandboxes holding the fixture company. A deleted entry stays recoverable for the vault's
soft-delete period to anyone allowed to manage its secrets.

## Alternatives rejected

- **Dry-run only on Azure:** no token leaves the laptop, but the loop is never proven there.
- **The executor stays on the laptop:** the laptop must be on and tunnelled, which is what slice 2
  set out to end.
- **A second vault with its own identity for the executor:** real separation on one VM needs pod
  identity, which k3s on a single VM does not give without far more machinery.

## Revisit if

A token reaches anything but a sandbox; more than one person has SSH to the VM; prod is built.
