# ADR-0027: the image is signed, and checked before the VM is created

- **Status:** Accepted with SPEC-014 (Roshan, 2026-12-19)
- **Spec:** [SPEC-014](../specs/SPEC-014-phase-7-signed-image-and-sbom.md)

## Context

The VM runs the digest `.env` names. A digest says which bytes, not who built them or whether they
were checked. CLAUDE.md rule 5 wants a signed artifact promoted by digest.

## Decision

1. `images.yml` scans (Trivy), lists (CycloneDX), pushes, signs (cosign, keyless) and records
   (GitHub attestations for provenance and the SBOM). Kaval's steps, for one image.
2. A HIGH or CRITICAL finding with a fix stops the publish. Exceptions live in
   `.github/trivy-ignore.yaml`, each with a reason and an end date.
3. `make staging-up` asks GitHub for the build record of the digest and creates nothing unless it was
   built by `images.yml` on `main`.

4. The build applies Debian's security updates on top of the pinned base. The first scan found 59
   fixable findings (7 CRITICAL), all Debian packages, in a base that was already the newest
   published. Builds are no longer reproducible byte for byte; the SBOM records what went in.

## Why two signatures

`gh attestation verify` needs nothing new on the laptop. The cluster (slice 3b) verifies the cosign
signature. Each is one step in the build, so both are made now.

*Corrected 2026-12-19: this said Flux verifies the signature. Flux checks what it downloads, not the
images pods run; Kyverno does that ([ADR-0028](0028-phase-7-flux-kyverno-and-promotion.md)).*

## Alternatives rejected

- **A signing key in a secret:** something to leak and rotate; keyless has neither.
- **Verify with cosign on the laptop:** another tool to install and pin.
- **Sign and never check:** a signature nobody verifies stops nothing.
- **Verify only in the cluster:** right in the end (3b), but there is no Flux yet.

## Consequences

- Images published before this have no record and are refused.
- A new CVE in the base image can stop a merge's image until the pin moves or an exception is agreed.
- Each signature is a permanent public log entry naming this repository and workflow.
- The check is on the laptop, so a person can skip it by running Terraform by hand. It protects
  against a wrong or tampered digest, not against the owner.
