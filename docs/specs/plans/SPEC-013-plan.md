# SPEC-013 plan — the whole loop on the VM

> **For agentic workers:** use `superpowers:executing-plans`. Each task is test first, then code, then
> a local commit. No push without Roshan's go.

**Goal:** check, propose, approve, act and watch a release with nothing of Thalam on the laptop.
**Architecture:** the slice 1 chart gains two always-on services, two support services and on-demand
Jobs; write settings travel by their own path and only for a live session.
**Spec:** [SPEC-013](../SPEC-013-phase-7-full-loop-on-the-vm.md)

**Constraints:** as SPEC-012's plan. No new Azure resource. No resource name, address, ID or token in
git. `agent` and the gateway never get a write or Slack setting. Executor mode defaults to `dry-run`.

**Gates (Roshan's go):** `vault-push`; the write-token push and removal; `staging-up`; running the
approver on the VM; going live; any push or merge.

## Settled while planning (read from the code, 2026-12-19)

- **No duplicates on a rebuilt database (R7):** `jira_write.py` lists the project's versions first and
  `snow_write.py` searches by `correlation_id`; both ask the sandbox, not the database.
- **Prometheus on Arm:** the pinned `v3.5.0` digest includes `linux/arm64`.
- **Found:** the fake service listens on loopback only and lives in `scripts/dev/`, which the image
  does not copy. The seed Job does not load the checker's or noter's evidence.

## Tasks

### T1 — ADR-0026: write tokens on a session VM (R1)
Files: `docs/adr/0026-phase-7-write-tokens-on-the-session-vm.md`, `docs/adr/README.md`.
- [ ] Which settings (Jira write email, token, project; ServiceNow URL, user, password); in the vault
      only between `staging-live` and `staging-dry`; only the executor's Secret; what root on the VM
      can still read; alternatives (dry-run only, executor on the laptop).

### T2 — Image and chart: Prometheus and the fake service (R9)
Files: `Dockerfile`, `scripts/dev/fake_service.py`, `deploy/chart/templates/watch.yaml` (new),
`values.yaml`, `test_chart.py`, `test_image.py`, `test_fake_service.py`.
- [ ] Failing tests: `--host` defaults to `127.0.0.1`; the image holds the fake service; both
      Services are `ClusterIP`; Prometheus scrapes the fake service by name; its image is pinned by
      the same digest as `compose.yaml`; no token mounted, not root.
- [ ] Add `--host`, the `COPY`, and the two Deployments with a ConfigMap and memory limits.

### T3 — Secrets per process (R2, R4)
Files: `secrets.json`, `write-secrets.json` (new), `vault_push.py`, `test_staging.py`,
`boot.py`, `.env.example`.
- [ ] Failing tests: `thalam-approver`, `-executor`, `-checker`, `-noter`, `-watcher` hold only what
      their code reads; no write or Slack name appears in any other Secret; `vault-push` and
      `boot.py` never read `write-secrets.json`.
- [ ] Add the Secrets. The executor's dry-run Secret holds the database password only.

### T4 — Approver and executor (R2, R3, R5, R6)
Files: `deploy/chart/templates/loop.yaml` (new), `test_chart.py`.
- [ ] Failing tests: one replica each, `Recreate`; executor runs `--loop` with `EXECUTOR_MODE`
      `dry-run` (planned as `--watch`, which is live-only); no file in the repo sets `live`; approval settings reach the approver only.
- [ ] Add the Deployments; extend the seed Job with `thalam_checker.seed` and `thalam_noter.seed`.

### T5 — One command per job (R8, R9)
Files: `scripts/ops/staging_run.py` (new), `test_staging_run.py`, `Makefile`.
- [ ] `make staging-run JOB=check|notes|deploy|watch COMPONENT=.. VERSION=..` renders a Job as JSON,
      pipes it to `kubectl apply` over SSH, waits and prints the log. `deploy` uses the loader's
      Secret. `make staging-degrade` / `staging-recover` call the fake service.
- [ ] Failing tests: a component or version outside the allowed pattern is refused before any SSH
      call; each job gets only its own Secret; nothing from the user reaches a shell.

### T6 — Records off the VM (R10)
Files: `scripts/ops/staging_records.py` (new), its test, `Makefile`.
- [ ] `make staging-records` copies `proposal`, `decision`, `execution`, `outcome` and `audit_event`
      to a timestamped file in the user's home; refuses a path inside the repository; an empty or
      failed dump is a failure, not an empty success.

### T7 — Live and back (R3, R4, R7)
Files: `scripts/ops/staging_live.py` (new), its test, `Makefile`.
- [ ] `make staging-live` pushes the write settings, makes the executor's write Secret on the VM and
      restarts it `live`. `make staging-dry` restarts it `dry-run`, deletes that Secret and deletes
      the vault entries (soft delete).
- [ ] Failing tests: both print names only; a half-done `staging-live` ends in `dry-run`;
      `staging-dry` is safe to repeat.
- [ ] `make azure-sweep` fails while a write entry is still in the vault.

### T8 — Docs, then live proof (R5 to R11)
- [ ] Lab 12, contracts and an architecture change record, `architecture.toml`, overview, cost note,
      README, ROADMAP, journal.
- [ ] Merge (**go**), so the image builds; put the digest in `.env`.
- [ ] Laptop approver off. **Go**, `vault-push`, `staging-up`. Check, propose, approve in Slack,
      dry-run steps; watch healthy and degraded; `staging-records`.
- [ ] **Go**, `staging-live`: one Jira version and one ServiceNow change; repeat on the same records;
      `staging-dry`.
- [ ] Record memory and click-to-outcome time. Roshan runs `staging-down`; sweep clean.

## Coverage

R1 T1 · R2 T3, T4 · R3 T4, T7 · R4 T3, T7 · R5 T4, T8 · R6 T4, T8 · R7 T7, T8 · R8 T5 ·
R9 T2, T5 · R10 T6 · R11 T8
