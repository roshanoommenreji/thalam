# SPEC-014 plan — a signed image with an SBOM

**Spec:** [SPEC-014](../SPEC-014-phase-7-signed-image-and-sbom.md). Test first, then code, local
commits. No push or merge without Roshan's go.

**Settled while planning (2026-12-19):** `gh attestation verify` on the public image needs no registry
login; against today's unsigned digest it fails with HTTP 404 (R7's refusal). Versions and checksums
are Kaval's: Trivy 0.74.0, cosign 3.1.4.

| Task | What | Files | Proves |
|---|---|---|---|
| T1 | Scan, SBOM, push by digest, sign, attest. Scan and SBOM also run on pull requests, so a finding shows before the merge; every publishing step is `main` only | `.github/workflows/images.yml`, `scripts/dev/test_image.py` | R1, R3, R4, R5 |
| T2 | The one exception file, each entry with a reason and an end date | `.github/trivy-ignore.yaml`, `test_image.py` | R2 |
| T3 | `staging-up` verifies the digest before anything is created | `scripts/ops/staging.py`, `test_staging.py` | R6 |
| T4 | ADR-0027, Lab 13, K9/K11 wording, architecture, README, ROADMAP, journal | `docs/`, `blueprint/` | — |
| T5 | Push and pull request (**go**): the scan runs for the first time. Fix findings. Merge (**go**); verify the published digest, then the old one | — | R1, R7 live |
