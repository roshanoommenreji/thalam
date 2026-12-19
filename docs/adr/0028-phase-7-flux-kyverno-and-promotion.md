# ADR-0028: Flux installs, Kyverno admits, and a pull request promotes

- **Status:** Accepted with SPEC-015 (Roshan, 2026-12-19)
- **Spec:** [SPEC-015](../specs/SPEC-015-phase-7-flux-promotion-and-admission.md)

## Context

The laptop rendered the chart into the VM's boot data, nothing defined prod, and the cluster would
run any image. Roshan asked for the industry-standard method.

## Decision

1. The VM boot installs Flux's controllers with `flux install`. Flux reads the public repository;
   there is no `flux bootstrap` and no git credential (Kaval ADR-0025).
2. Flux applies three steps in order: Kyverno, the signature rule, the app.
3. A Kyverno `ImageValidatingPolicy` accepts the app image only if `images.yml` on `main` signed it.
   Audit on the first staging boot, then `Deny` by a pull request. A check that cannot be made is a
   refusal.
4. `make staging-verify` writes a pass record; `make promote` opens the pull request that moves the
   digest and the commit to prod; merging it is the approval; CI refuses prod without a record.
5. Prod takes Kyverno, the rule and the chart from the commit that passed. Only the digest is read
   from `main`. So a later change on `main` cannot reach prod untested.
6. Prod is the same VM size in its own session, with the executor in dry-run.
7. Flux's own network policies are switched off, because they allow all egress. The boot script and
   the Kyverno manifest apply the repository's rule that no pod reaches the VM's identity address.

## Why Kyverno, and why not Flux's own verification

Flux's `verify` checks what Flux downloads (manifests and charts), not the images pods run. Checking
a pod's image is an admission controller's job. Kaval uses Kyverno. Before building, its tool was run
in CI on one signed and one unsigned image of ours: admitted and refused.

## Alternatives rejected

- **Laptop and CI checks only:** nothing stops an unsigned image inside the cluster.
- **Sigstore policy-controller:** does the same check; Kyverno is what Kaval runs.
- **`flux bootstrap`:** needs a token that can write to the repository.
- **Flux image automation:** writes to git by itself; the promotion would not be a person's act.
- **Prod following `main`:** a chart change would reach prod without passing staging.

## Consequences

- A new image or chart change reaches staging only once it is merged.
- The pass record is as honest as the laptop that wrote it; the merge review is the control.
- Whoever administers the VM can delete the policy. It stops mistakes and unsigned images, not the owner.
- Prod shares staging's Key Vault, Slack app and sandboxes.
- Two more things to keep pinned and current: Flux and Kyverno. Their memory use is not yet measured.
- The command-line check is not the in-cluster controller: the first staging boot must show the same.
