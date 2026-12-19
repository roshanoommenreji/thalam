# Lab 11: first boot on Azure

> **Status 2026-12-19:** booted twice. Proven live: the chat's answer, the refused VM size, the port
> scan, a safe second `staging-up`, the tunnel fix. Still open: the VM switching itself off, the
> nightly brake deleting a forgotten VM, and a second teardown (see "Still to prove").

What you will see: one Arm VM is created from nothing, runs Thalam's web chat with a local model,
and is deleted again. Cost: about ₹14 an hour while it exists. Design:
[SPEC-012](../specs/SPEC-012-phase-7-first-boot.md),
[ADR-0025](../adr/0025-phase-7-one-vm-and-its-brake.md).

## Before you start

- Labs 02 and 04 done (Jira sandbox read token, Entra sign-in).
- `az login`, Terraform and Helm installed, the guardrails applied (Lab 00).
- In `.env`: `KEY_VAULT_NAME` (any globally unique name), the settings listed in
  `infra/modules/staging-vm/secrets.json`, and a `POSTGRES_PASSWORD` that is not the placeholder.
- The image: merging to `main` builds it on GitHub's Arm runner. The digest the `images` workflow
  printed goes in `deploy/apps/staging/release.yaml` by pull request (before SPEC-015 it went in
  `.env`; [Lab 14](14-flux-and-promotion.md) also covers how the app is now installed).
- An SSH key, and your public address:

```
ssh-keygen -t ed25519 -f ~/.ssh/thalam_staging
# .env: STAGING_SSH_FROM=<your-address>/32
```

## Once: the guardrails and the secrets

```
make guardrails-plan
make guardrails-apply     # adds the Key Vault, the one-VM rule, the brake's new role
az search service update --name <your-search> --resource-group rg-thalam --semantic-search free
make kb-check
make vault-push           # sends the listed values to the vault; prints names only
```

The `az search` line is needed after every apply: Terraform clears free semantic search and cannot
set it (ADR-0019, point 8).

## Each session

```
make staging-up           # refuses unless every guardrail holds
```

It prints an `ssh` command. Run it in its own terminal, leave it open, then go to
<http://localhost:8000>, sign in and ask:

```
What must ship before cart-api 2.3?
```

Expected: `pricing-svc` 1.8.0 first, because `cart-api` 2.3.0 needs it at 1.8.0 or later.

```
make staging-down
make azure-sweep          # must end CLEAN
```

## Measured (2026-12-19, `Standard_D4ps_v6`, eastus2)

| What | Value |
|---|---|
| `staging-up` (9 resources) | about 4 minutes |
| First boot (`cloud-init` finished) | 1 minute 30 seconds |
| All pods up after the VM | about 4 minutes |
| Answer: pick + phrase, both local | 15.0 s + 10.3 s |
| Hosted model cost | ₹0 (`LLM_HOSTED_ROUTES` empty) |
| Memory in use after an answer | 4.7 of 15.9 GB (model 2.8 GB, web app 0.9 GB) |
| Disk used | 17 of 61 GB |
| VM lifetime | about 40 minutes, about ₹10 (estimate, not the invoice) |

16 GB leaves room for slice 2's services. An 8 GB VM would also have held this slice.

## When it goes wrong

| What you see | Why, and what to do |
|---|---|
| `localhost refused to connect` | No tunnel is open. Run the `ssh` command again |
| The tunnel closes at once | An earlier `port-forward` still holds port 8000 on the VM. SSH in, `pgrep -af port-forward`, stop it. `ssh -t` (now printed) prevents it |
| The web app restarts once | It started before the seed job made its database role. It recovers by itself |
| `waiting for vault entry` in `/var/log/cloud-init-output.log` | The VM's new role has not reached the vault yet. It retries for 5 minutes |
| `not a complete SSH2 Public Key` on `staging-down` | Fixed: destroy now passes your real public key, which the provider validates |

## Proven on the second boot (2026-12-19)

| Check | Result |
|---|---|
| Another VM size (R1) | `az vm create --validate`: `D4ps_v6` accepted, `D2ps_v6` `RequestDisallowedByPolicy`; nothing created. Pass `--os-disk-size-gb 64`, or the policy refuses both |
| Port scan (R7) | TCP 1 to 65535: only 22 open. One inbound rule, from one /32. UDP not scanned |
| `staging-up` again (R3) | "No changes", every guardrail PASS |
| Tunnel with `ssh -t` | HTTP 200 through it; no `port-forward` left on the VM after it dropped |
| `make azure-sweep ARGS=--expect-staging` | CLEAN, 11 of 11 |

A fast port scan silently misses open ports. Scan at about 150 ports a second and mix in known-open
checks of port 22; if the scan does not find 22, it proves nothing.

## Still to prove

- A second teardown with `staging-down` (R3 asks for two).
- The VM deallocates itself after 6 hours (R5).
- A VM left up overnight is gone after the 02:00 brake (R4), and the sweep fails on leftovers (R6).

Until R4 and R5 are proven, delete the VM yourself and run the sweep.
