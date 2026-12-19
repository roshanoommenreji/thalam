# SPEC-014 — Phase 7, slice 3a: a signed image with an SBOM

- **Status:** Approved
- **Roadmap phase / Jira:** Phase 7 · THL-8
- **Approved by / date:** Roshan, 2026-12-19

> One page. `CLAUDE.md` wins over anything written here.

## Intent

The VM runs whatever digest `.env` names. After this slice the image is scanned before it is
published, carries a signed record of where it was built and what is in it, and the VM is not
created for an image that does not verify.

## Out of scope

- Flux, promotion by digest, prod values (slice 3b). Restore drill (slice 3c).
- Admission checks inside the cluster; third-party images (they stay pinned by digest).
- Scheduled rescans of published images.

## Numbers

₹0: free runners, registry, attestations and Sigstore for a public repository. No Azure resource, no
model call. No personal data.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Slice 3 as one spec or split? | Split, signing first | 2026-12-19 |
| 2 | Where does prod run (3b)? | The same VM, in its own session | 2026-12-19 |
| 3 | What does the restore drill prove (3c)? | A dump on the laptop, restored into a fresh VM | 2026-12-19 |

## Design

`images.yml`, on `main`: build, offline screen check (as today), **Trivy scan**, **CycloneDX SBOM**,
push, **cosign keyless sign** of the pushed digest, **GitHub attestations** for build provenance and
the SBOM. Kaval's `release.yml`, for one image. The job gains `id-token: write` and
`attestations: write`. The scan and SBOM also run on pull requests, so a finding shows before the
merge; nothing is pushed or signed there (amended 2026-12-19). Trivy and cosign are downloaded and checked against pinned checksums; any
action is pinned by commit.

`make staging-up` runs `gh attestation verify` on `STAGING_IMAGE_DIGEST`, requiring this repository,
`images.yml` and `refs/heads/main`. Cosign's signature is what Flux will check in 3b.

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-014-R1 | A HIGH or CRITICAL vulnerability that has a fix stops the build before the push | workflow test; live |
| SPEC-014-R2 | An accepted finding is listed in one file with its reason and an expiry date | test |
| SPEC-014-R3 | Each published digest has a CycloneDX SBOM attested to it | workflow test; live |
| SPEC-014-R4 | Each published digest is signed with cosign (keyless) and has build provenance; no signing key or new secret exists | workflow test; live |
| SPEC-014-R5 | A pull request can neither publish nor sign | workflow test |
| SPEC-014-R6 | `staging-up` creates nothing unless the digest verifies as built by `images.yml` on `main`; a failed or unreachable check is a refusal | ops test; live |
| SPEC-014-R7 | An image not built that way is refused | live, with the unsigned digest from PR #77 |

## Failure and safety

- **GitHub or Sigstore down:** the build fails, or `staging-up` refuses. Fail closed; wait and retry.
- **A new CVE in the base image** stops a merge's image, not the merge. Fix the pin, or R2.
- **Public log:** each signature writes a permanent entry to Sigstore naming this repository.
- **Limit:** verification proves which workflow built the image, not that the code is good. Whoever
  can merge to `main` can publish a verified image. The check runs on the laptop, so it can be
  skipped by hand; 3b moves it into the cluster.
- **Older digests** have no attestation and will be refused. Run slice 2's live session on the
  current one before this merges, or use the first signed one.
- **Unchecked, for the plan:** whether today's image passes the scan; whether `gh` needs a registry
  login to verify a public image; the scan's time on an image this size.

## Done when

A merge publishes a scanned, signed image with its SBOM; `staging-up` accepts its digest and refuses
an unsigned one; Lab 13 says how to check it by hand.

## Measured (filled in at the end)

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?
