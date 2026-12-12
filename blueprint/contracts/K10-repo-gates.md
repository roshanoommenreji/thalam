# K10: repo gates (CI checks, ruleset, commit rules, the spec-to-test table)

> **Live: frozen from day one.** Approved at G-truth (PR #26); the sixth check added by ACR-004
> (ARCH-2.1, ruleset changed in PR #54). Providers: C07 `ci-and-rules`
> (`.github/`, hooks) and C04 `repo-checks` (`scripts/dev/`). These are the interfaces between a
> change and `main`. Confidence: high for the files, and for the ruleset: on 2026-12-12 the live
> GitHub ruleset was written from `.github/rulesets/main.json` and a merge was refused until its
> checks were green.

## Required checks on `main` (`.github/rulesets/main.json`)

`lint`, `test`, `secrets`, `codeql (python)`, `codeql (actions)`, `evals`. Pull request only; squash merge
only; linear history; no deletion; no force push; zero required approvals; no bypass actors.
Job names in `ci.yml` and `codeql.yml` are short on purpose: renaming one un-requires it.

| Job | Runs |
|---|---|
| `lint` | `uv sync --locked --all-extras`, `make lint`, and on a PR `check_commits.py --range <base>..<head> --branch <head ref>` |
| `test` | Postgres service (the compose image, by digest); `alembic upgrade head`, `alembic check`, downgrade to base then upgrade, `db_roles.py`, `pytest -ra` with `THALAM_REQUIRE_DB=1`, `spec_coverage.py` |
| `secrets` | gitleaks v8.30.1 (sha256-checked), `gitleaks git` over the whole history |
| `codeql` | python and actions, from `codeql.yml` |
| `evals` | Ollama as a service (the image pinned by digest); pulls `granite4:3b`; `pytest evals/chat -ra` with `THALAM_REQUIRE_MODEL=1`, so a missing model fails. About 13 minutes, 30-minute timeout (SPEC-003-R14) |

Actions are pinned to full commit SHAs; the token is read-only; no job reads a secret. Dependabot
opens weekly grouped PRs (Saturdays) for `github-actions` and `uv`.

## Commit rules (`scripts/dev/check_commits.py`, SPEC-001-R5)

1. Subject `<type>[(scope)][!]: <text>`, type one of `feat`, `fix`, `docs`, `infra`, `chore`.
2. At most 100 characters. Merge and revert commits are exempt.
3. On a story branch (name carries `THL-<n>`), the subject carries that key.
4. No Jira smart-commit commands (`#comment`, `#time`, `#done`).
5. In CI only: no `fixup!` or `squash!` commits.
6. Branches are `type/THL-<n>-slug`. The hook is installed only where someone ran `make hooks`.

## The spec-to-test table (`scripts/dev/spec_coverage.py`, SPEC-001-R8)

- A spec is `docs/specs/SPEC-NNN-<slug>.md` with a `- **Status:** Draft|Approved|Built|Amended|Retired`
  line and a requirements table whose rows start `SPEC-NNN-Rn`, with a "Proved by" column.
- A test or script cites a requirement with a comment line `covers: SPEC-NNN-Rn[, ...]` after `#`, `//`,
  `--`, `;`, `*` or `<!--`. A requirement with no citation and no live proof fails the check.
- A Draft or Approved spec may name proof files not written yet (they are listed under "Not written
  yet"); from Built a missing file fails.
- A Built spec whose lab still says `_not run yet_` fails.
- Exit 0 prints the table; the `test` job also writes it to the job summary.

## Change rule

Changing a required check, the commit types or the table's grammar is an ACR. Adding a check to CI
does not become required until `main.json` and the live ruleset both change.
