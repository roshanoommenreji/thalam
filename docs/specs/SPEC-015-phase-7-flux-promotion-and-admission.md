# SPEC-015 — Phase 7, slice 3b: Flux, promotion by digest, signed images only

- **Status:** Approved
- **Roadmap phase / Jira:** Phase 7 · THL-8
- **Approved by / date:** Roshan, 2026-12-19 (with question 5 and the prod commit pin)

> One page. `CLAUDE.md` wins over anything written here.

## Intent

The laptop pushes the app into the VM with Helm, nothing defines prod, and the cluster would run any
image. After this slice Flux installs what git says, prod receives only what passed staging, and the
cluster refuses an app image that `images.yml` on `main` did not sign.

## Out of scope

Restore drill (3c). Admission rules for third-party images (they stay pinned by digest). Image
automation that raises PRs by itself. A second VM or cluster.

## Numbers

No new Azure resource; a prod session is billed like a staging one (about ₹14 an hour, one at a time,
each with its own go). Flux and Kyverno memory on the 16 GB VM is **unmeasured**; about 4.7 GB was in
use after an answer. No personal data.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | What does Flux take over? | Staging and prod | 2026-12-19 |
| 2 | Who moves a digest to prod? | A make command opens a PR; merging it approves | 2026-12-19 |
| 3 | What counts as passing staging? | A recorded check run | 2026-12-19 |
| 4 | Does the cluster refuse unsigned images? | Yes, with Kyverno, in this slice (industry standard) | 2026-12-19 |
| 5 | Executor on prod: dry-run too? *(default to approve)* | Yes, dry-run; live writes need their own story | |

## Design

- `staging-up` (and a prod twin) creates the VM and Secrets as today, then runs `flux install` and
  applies the environment's Flux objects. No `flux bootstrap`, so no git write token (Kaval ADR-0025).
- One chart. `deploy/clusters/staging/` and `prod/` (the usual Flux layout) hold each environment's
  image digest. Real addresses and names stay in a Secret made at boot.
- Flux installs Kyverno first, then the `ImageValidatingPolicy`, then the app.
- **Staging** follows `main`. **Prod is pinned to the git commit that passed staging**, so the chart
  and policy are promoted with the digest, not only the image.
- `staging-verify` checks the running staging and writes a pass record (digest, commit, time,
  results; no names or addresses). `promote` refuses without a record or a verifying signature, else
  opens the PR. CI repeats both checks on it.

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-015-R1 | Flux installs the app in both environments; the laptop no longer runs `helm` | ops test; live |
| SPEC-015-R2 | Flux has read-only access to git and no git credential exists on the VM | test; live |
| SPEC-015-R3 | The cluster refuses a pod whose app image is not signed by `images.yml` on `main` | manifest test; live, with the unsigned PR #77 digest |
| SPEC-015-R4 | Once enforcing, a check that cannot be made is a refusal (`failurePolicy: Fail`) | manifest test |
| SPEC-015-R5 | No app pod starts before the policy is in force | manifest test; live |
| SPEC-015-R6 | A pass record is written only when every check passes on the digest actually running | test; live |
| SPEC-015-R7 | `promote` opens no PR without a matching pass record and a verifying signature; it never merges | test |
| SPEC-015-R8 | CI fails a change to the prod digest or commit that has no matching record | CI test |
| SPEC-015-R9 | Prod runs the digest and commit that passed, and nothing newer on `main` | manifest test; live |
| SPEC-015-R10 | No secret, address or resource name is in git | gitleaks; test |
| SPEC-015-R11 | CI builds everything the clusters would apply and refuses an object that does not match its schema, a misspelt field or a kind with no schema included | test; CI job `manifests` |
| SPEC-015-R12 | The app's HelmRelease allows a slow first install (a 15-minute limit) and retries a failed install or upgrade instead of giving up, the same on staging and prod | test; live |

R11 was added after approval (Roshan, 2026-12-19): until it, a misspelt field in a Flux or Kyverno
file would first have shown on a billed staging VM.

R12 was added after prod's first boot (2026-12-20): the image pull took about 4.5 of Helm's default
5 minutes, the install failed, and Flux does not retry by default. A forced reconcile fixed it by
hand. The fix is `spec.timeout: 15m` and `RetryOnFailure` for install and upgrade (Flux helm-controller
docs: it suits workloads with a long rollout that cannot tolerate rollback).

## Failure and safety

- **Flux or git unreachable:** what runs keeps running; a fresh VM gets no app. Visible in Flux status.
- **Kyverno down or Sigstore unreachable:** new app pods are refused. Turn enforcing off only by a PR.
- **Bad release:** a PR restores the previous digest and commit, with its earlier record.
- **Trust:** whoever merges to `main` controls both environments, and a pass record is only as honest
  as the laptop that wrote it; the merge review is the control. A VM admin can remove the policy.
- **Unchecked, for the plan:** that Kyverno reads cosign 3.1.4's signature format; current Flux and
  Kyverno versions, Arm images and memory; how CI verifies the attestation.

## Done when

On a staging boot Flux installs the app, the unsigned digest is refused and a pass record is written; a
merged promotion PR runs that digest in a prod session; Lab 14 reproduces it. Rollout: the policy is
watch-only for the first staging boot, then enforcing.

## Measured (filled in at the end)

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?

Run live on 2026-12-20 (Lab 14): R1 and R2 (Kyverno, then the rule, then the app, in that order),
R3 (unsigned pod refused, signed admitted), R4 to R7 (`staging-verify` 10 of 10, a record, `make
promote` opened PR #84), R8 and R9 (prod ran the digest and commit that passed, nothing newer;
chart `0.1.0+af6c5d80c761`). Memory: Flux about 160 MiB, Kyverno about 200 MiB.
**One defect found live:** prod's first Helm install failed at the 5-minute default (the image pull
took about 4.5 minutes) and Flux does not retry; fixed by hand with one forced reconcile, then by R12.
R12 is not yet proved on a cluster: that waits for the next session. Hours, pages and tokens were not
counted.
