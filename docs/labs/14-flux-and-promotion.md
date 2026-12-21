# Lab 14: Flux, a signature rule and promotion to prod

> **Status 2026-12-20: every step run once, staging and prod.** Flux installed Kyverno, the rule and
> the app in that order. The rule was turned to `Deny`: an unsigned pod was refused ("the image is
> not signed by images.yml on main"), a signed one admitted. `make staging-verify` passed 10 of 10
> and wrote a record; `make promote` opened the prod PR (#84); a prod session ran the same digest
> and commit. Memory: Flux about 160 MiB, Kyverno about 200 MiB, 2.7 of 15 GiB used in all.
> **Found:** prod's first install failed at Helm's 5-minute limit and was not retried. Fixed in
> the files (15 minutes, `RetryOnFailure`; see the table below); the fix is not yet run on a VM.

What you will see: the VM installs the app from git, refuses an unsigned one, and prod receives only
what passed staging. Cost: a VM session is about ₹14 an hour; staging and prod are two sessions.
Design: [SPEC-015](../specs/SPEC-015-phase-7-flux-promotion-and-admission.md),
[ADR-0028](../adr/0028-phase-7-flux-kyverno-and-promotion.md).

## Before you start

- Labs 11 to 13 done: guardrails applied, `make vault-push`, an SSH key, `gh auth status`.
- The slice is merged to `main`: Flux installs what `main` holds, not your folder.

## Check the files first, with no cluster

`python scripts/dev/render_manifests.py <folder>` writes what Flux and the chart would apply
(needs `kubectl` and `helm`). CI's `manifests` job runs it on every pull request and checks the
output with kubeconform against the schemas of the VM's Kubernetes and Flux versions and Kyverno's.
It catches a wrong field or type, not wrong behaviour.

## Where things are

| Path | What |
|---|---|
| `deploy/clusters/staging/`, `prod/` | what that environment's Flux applies, in order |
| `deploy/platform/` | Kyverno and the signature rule |
| `deploy/apps/staging/release.yaml` | the digest staging runs; change it by pull request |
| `deploy/apps/prod/`, `deploy/clusters/prod/source.yaml` | written by `make promote` |
| `deploy/records/` | pass records |

## Staging

1. `make staging-up`. Then open the tunnel it prints.
2. On the VM (`ssh`, then `sudo -i`): `flux get all -A --kubeconfig=/etc/rancher/k3s/k3s.yaml`.
   Expected: `kyverno`, `policy`, `app` ready, in that order.
3. Audit first: `k3s kubectl get policyreport -A` should show no failure for the app pods. Note the
   memory Flux and Kyverno use (`free -h`, `k3s kubectl top pods -A`).
4. Turn the rule on: a pull request changing `validationActions: [Audit]` to `[Deny]` in
   `deploy/platform/policy/policy.yaml` (and the test that expects `Audit`). Merge it.
5. Prove the refusal:
   `k3s kubectl apply -f` the file `deploy/platform/checks/unsigned.yaml`. Expected: refused, "not
   signed by images.yml on main". `signed.yaml` is admitted.
6. `make staging-verify`. Expected: every line `PASS`, and a file in `deploy/records/`.

## Prod

1. `make promote`, review the pull request, merge it. CI must be green.
2. `make staging-down` (yours to run), then `make prod-up`.
3. Expected: the same digest; `flux get sources git -A` shows `thalam-release` at the passed commit.
4. Delete the VM and run `make azure-sweep`.

## When it goes wrong

| What you see | Why, and what to do |
|---|---|
| `app` waits on `policy` or `kyverno` | Read that step's status; nothing later starts, on purpose |
| App pods refused | The image is unsigned, or Sigstore or the registry cannot be reached |
| `chart is that commit` fails | The check expects Flux to label the chart `+<commit>`; confirm with `flux get helmreleases -A` |
| `prod-up` says nothing is promoted | No `deploy/apps/prod/release.yaml` on `main` yet |
| An up command says the other VM exists | Delete it first; one VM is allowed |
| `thalam` HelmRelease says "install failed ... timeout waiting for Job" | The images were still pulling. The file now waits 15 minutes and retries every 2; if an old file is on the VM, force one retry: `flux reconcile helmrelease thalam -n flux-system --force` |

**Roll back prod:** a pull request that restores the previous `release.yaml` and `source.yaml`; their
record is still in `deploy/records/`.
