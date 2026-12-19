# Lab 13: a signed image with a parts list

> **Status 2026-12-19: run.** The first signed image verifies (build record and SBOM) and an unsigned
> one is refused. Not yet tried: `make staging-up` itself with either digest.
>
> The first scan stopped on 59 fixable findings (7 CRITICAL) in the base image's Debian packages,
> although the base was the newest published. The second found 5: old `setuptools` and `wheel` in the
> system Python, and two in OPA 1.23.2. Security updates in the build, removing the unused tools and
> OPA 1.23.3 cleared them, with no exception.

What you will see: a merge publishes an image that says where it was built and what is in it, and
`make staging-up` refuses any other. Cost: ₹0. Design: [SPEC-014](../specs/SPEC-014-phase-7-signed-image-and-sbom.md),
[ADR-0027](../adr/0027-phase-7-signed-image-checked-before-the-vm.md).

## Before you start

`gh` installed and signed in (`gh auth status`).

## What a merge does

`.github/workflows/images.yml`: build → offline screen check → Trivy scan → SBOM → push → cosign
sign → build record → SBOM record. A pull request stops after the SBOM.

The digest is in the run's summary. To run it, put it in `deploy/apps/staging/release.yaml` by a
pull request ([Lab 14](14-flux-and-promotion.md); before SPEC-015 it went in `.env`).

## Check it by hand

```
gh attestation verify oci://ghcr.io/roshanoommenreji/thalam@sha256:<digest> \
  --repo roshanoommenreji/thalam \
  --signer-workflow roshanoommenreji/thalam/.github/workflows/images.yml \
  --source-ref refs/heads/main
```

Expected: success. In Git Bash, prefix the command with `MSYS_NO_PATHCONV=1`. For the parts list add
`--predicate-type https://cyclonedx.org/bom --format json`.

## The refusal

The same command with `sha256:a9f7604b03bb0462dd109f30961019f3bedb76b33f0f3151e1b3732adf91b91a`
(published before signing) fails with `HTTP 404`. `make staging-up` with that digest prints
`REFUSED  the image did not verify` and creates nothing.

## When it goes wrong

| What you see | Why, and what to do |
|---|---|
| The scan step fails | A fixable HIGH or CRITICAL. Move the pin or package. If it cannot be moved yet, propose an entry in `.github/trivy-ignore.yaml` for Roshan to approve |
| `REFUSED` for a fresh digest | `gh auth status`; GitHub reachable; the run finished all its steps |
| A published image with no record | The run failed after the push. Re-run it |
