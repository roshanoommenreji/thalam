# ADR-0025 — One Arm VM for Phase 7, and the brake that deletes it

- **Status:** Accepted (Roshan approved it with the SPEC-012 plan, 2026-12-18)
- **Date:** 2026-12-18
- **Deciders:** Roshan
- **Story:** THL-8 · amends [ADR-0014](0014-azure-cost-guardrails.md) · [SPEC-012](../specs/SPEC-012-phase-7-first-boot.md)

## Context

ADR-0014 denies virtual machines on Thalam's resource group, and said Phase 7 may lift that only by
an ADR. Phase 7 starts now. Nothing suitable can run all month inside ₹1,500
([ADR-0013](0013-cost-ceiling-1500-inr.md)). Prices in `eastus2` on 2026-12-18: `Standard_D4ps_v6`
₹13.01 an hour (`B4ps_v2`, ₹12.45, has a quota of 0 vCPUs on this subscription), a 64 GB Standard SSD ₹446 a month, a public IPv4 ₹0.46 an hour.

The local model writes every chat answer (SPEC-004), so it has to run beside the services, which
needs about 16 GB. AKS was considered: its documentation asks for a system pool of at least two
4-vCPU nodes and refuses B-series, about ₹30 an hour.

## Decision

1. **k3s on one Arm VM**, `Standard_D4ps_v6`, created per session and deleted after it. State is not
   kept: the database is reseeded on each boot.
2. **The policy allows exactly that VM.** Virtual machines leave the deny list, and a custom rule
   denies any VM unless it has the one name, the one size, East US 2, an OS disk of 64 GB or less and
   no data disk. Scale sets, AKS, NAT, gateways, Front Door and managed databases stay denied.
3. **The brake also deletes the VM**, then its NIC, public IP and disk: every night at 02:00 IST and
   at the budget lines. Its role gains only read and delete on those four types, on `rg-thalam`.
4. **The VM deallocates itself** after 6 hours, with its own identity, which may do only that to
   itself and read the vault.
5. **Key Vault lives with the guardrails** (permanent, RBAC), the VM in a second Terraform root, so
   deleting the VM cannot delete a guardrail.
6. **Claude Code may run `make staging-down`** (Roshan, 2026-12-18), which destroys the staging root
   only. It takes effect when Roshan removes `Bash(terraform destroy:*)` from
   `.claude/settings.json`; until then `staging-down` is Roshan's. Destroying the guardrail root
   stays denied.

## The worst case

| Failure | Cost until something stops it |
|---|---|
| Forgotten VM, self-deallocate works | 6 h × ₹14 = ₹84, then disk and IP until 02:00 |
| Self-deallocate fails, brake works | at most 24 h, about ₹336 |
| Both fail | about ₹10,300 a month; the budget e-mails at ₹1,050 are the last warning |

The third row passes the ceiling. It needs two independent failures and several ignored e-mails, and
`make azure-sweep` at the end of every session is the check that finds it.

## Alternatives rejected

- **AKS:** about four times the hourly price for the same work.
- **k3d on the laptop first:** the laptop's memory is already over-used.
- **An 8 GB VM:** nearly full with the local model, and slow to answer.
- **A hosted model writing the answers:** changes what data leaves (SPEC-004).
- **A stopped VM kept between sessions:** disk and IP alone are about ₹785 a month.
- **A second resource group for the VM:** it would need its own policy, budgets and sweep.

## Revisit if

The brake or the self-deallocate fails once; two months cross alarm 1; slice 2 does not fit in 16 GB.
