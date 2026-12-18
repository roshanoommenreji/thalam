# Thalam: platform architecture, as it is (draft for G-truth)

> Source: `compose.yaml`, `infra/`, `.github/`, `scripts/ops/`, `docs/labs/00-foundations.md`. Azure,
> GitHub settings and `.env` were **not** read live, so everything about them is marked UNCONFIRMED.

## Where things run

| Place | What runs there | Evidence | Confirmed? |
|---|---|---|---|
| The laptop (Windows, Git Bash, uv, make, Docker Desktop) | all code, all tests, Postgres in Docker, every `make` target | `Makefile`, `compose.yaml`, journals | yes (code), not run here |
| Postgres 16 + pgvector in Docker | twenty-four tables (ARCH-2.9), `127.0.0.1` only, credentials from `.env`, image pinned by digest | `compose.yaml`, `test_compose.py` | code yes; no container was started |
| GitHub (public repo) | CI, CodeQL, Dependabot, the ruleset | `.github/`, `gh pr list` showed 24 PRs | PRs yes; live ruleset UNCONFIRMED |
| Azure (one resource group) | Foundry account and project, policy, two budgets, brake runbook, nightly schedule, action group | `infra/`, Lab 00, journal 2026-11-22 | UNCONFIRMED live |
| Claude on Microsoft Foundry | one parked deployment, Claude Haiku 5.5, capacity 1 | `foundry_park.py` | UNCONFIRMED: parked by default |

There is **no staging, no prod and no deployed service**: Phase 7 plans k3d, then k3s or AKS. No image is
built (the pilot's rule 2, arm64, is not yet touched).

## Cost fence (the one live piece of operations)

Ceiling 1,500 rupees a month, plan 750, the model 1,000. Two budgets with alerts, an action group, a
brake runbook that deletes the deployment at the brake line and every night, Azure Policy limiting the
resource group to one model and a capacity cap of 3, and `make azure-sweep` as an exit gate. Every
number lives once in `guardrails.json` and a test checks the documents quote it (K11).

## Settings and secrets

`.env` (gitignored) holds every credential; `.env.example` holds placeholders. Code reads one name at a
time through `thalam_shared.env.setting`. gitleaks runs in a pre-commit hook (only where installed) and
over the whole history in CI (K3, K10).

## Platform risks seen in the code

- Terraform is never `validate`d or `plan`ned in CI; only Python tests cover `infra/` (drift item 8).
- Hooks are local: they exist only where `make hooks` was run, so a fresh clone commits without them.
- `.claude/settings.json` references `make` targets and tools that do not exist (`up`, `down`, `nuke`,
  `lab-up`, kubectl, helm, opa).
