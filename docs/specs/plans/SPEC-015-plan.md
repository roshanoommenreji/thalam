# SPEC-015 plan — Flux, promotion by digest, signed images only

**Spec:** [SPEC-015](../SPEC-015-phase-7-flux-promotion-and-admission.md). Test first, then code, local
commits. No push, merge or billed start without Roshan's go.

**Looked up while planning (2026-12-19), not tried:**

- Current releases: Flux 2.10.2, Kyverno 1.20.0 (chart 3.10.0). 1.20.1 is only a candidate.
- **Open risk:** Kyverno [#16664](https://github.com/kyverno/kyverno/issues/16664) reports cosign 3
  signatures on GHCR read as "no signatures found" on 1.18.2. A comment there says cosign 3.1.4 (ours)
  did not reproduce it, on another registry. Nobody has tried our images. T1 settles it.
- [#18349](https://github.com/kyverno/kyverno/issues/18349) is for plain-HTTP registries only; ours is
  HTTPS.

**Layout** (the usual Flux one):

```
deploy/clusters/staging/   what staging's Flux applies: digest, follows main
deploy/clusters/prod/      digest and the pinned release commit
deploy/platform/           Kyverno (HelmRelease) and the ImageValidatingPolicy
deploy/records/            one pass record per promoted digest
```

| Task | What | Files | Proves |
|---|---|---|---|
| T1 | **Gate.** The Kyverno CLI, pinned and checksum-verified, runs our policy against the signed digest (admitted) and the unsigned PR #77 one (refused), as a CI job on the pull request. Fails: stop, and bring Roshan the options in an ADR | `deploy/platform/policy.yaml`, `.github/workflows/` | R3 |
| T2 | Policy: our image name, `images.yml` on `main`, `failurePolicy: Fail`, audit first | `deploy/platform/`, manifest tests | R3, R4 |
| T3 | Flux objects for both environments; order is Kyverno, policy, app (`dependsOn`, `wait`) | `deploy/clusters/`, manifest tests | R1, R5, R9 |
| T4 | VM boot installs a pinned Flux (`flux install`), no `bootstrap`, no git credential; `staging.py` stops rendering the chart and checks the digest in git; `STAGING_IMAGE_DIGEST` goes | `infra/modules/staging-vm/`, `scripts/ops/staging.py` | R1, R2, R10 |
| T5 | `make staging-verify`: pods ready, running digest and commit as git says, test requests answered; writes the record only if all pass | `scripts/ops/`, tests | R6 |
| T6 | `make promote` opens the PR (never merges); CI checks record and attestation on any prod change | `scripts/release/`, `ci.yml` | R7, R8 |
| T7 | `prod-up`: the same VM root with `THALAM_ENV=prod`, executor dry-run | `infra/`, `scripts/ops/`, Makefile | R9 |
| T8 | ADR-0028 (Flux and Kyverno), correct ADR-0027's Flux line, ACR-016, Lab 14, architecture, cost, README, ROADMAP, journal | `docs/`, `blueprint/` | — |
| T9 | Push and pull request (**go**); merge (**go**). Staging boot (**go**): audit, record memory, then a PR turns enforcing on; refuse the unsigned digest; write the record. Promote; prod boot (**go**) | — | live |

**To read before T3 and T7:** how `app.yaml` and its siblings take per-environment values, and what the
services do differently when `THALAM_ENV=prod`.
