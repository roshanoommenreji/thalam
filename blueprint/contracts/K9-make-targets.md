# K9: make targets (the developer command line)

> **Live: frozen from day one.** Approved at G-truth (PR #26); four targets added by ACR-004
> (ARCH-2.1) and four more by ACR-006 (ARCH-2.3: `screen-models`, `web`, `web-build` and `web-test`, with SPEC-005) and four more by ACR-007 (ARCH-2.4: `snow-seed`, `snow-check`, `kb-load` and `kb-check`, with SPEC-006) and six more by ACR-008 (ARCH-2.5: `proposals`, `decide`, `executor`, `executor-live`, `opa-install` and `policy-test`, with SPEC-007) and two more by ACR-009 (ARCH-2.6: `approver` and `executor-watch`, with SPEC-008) and two more by ACR-010 (ARCH-2.7: `seed-evidence` and `check`, with SPEC-009) and three more by ACR-011 (ARCH-2.8: `seed-notes-sources`, `notes` and `calendar`, with SPEC-010) and four more by ACR-012 (ARCH-2.9: `fake-service`, `watch-up`, `deploy` and `watch`, with SPEC-011) and three more by ACR-013 (ARCH-2.10: `vault-push`, `staging-up` and `staging-down`, with SPEC-012) and `retention` by ACR-019 (ARCH-2.16, with SPEC-019), 54 in all. Provider: C07 `ci-and-rules` (the `Makefile`), which calls scripts owned
> by C02, C04, C05, C06 and the chat agent. This is the pilot's only CLI today: CI calls
> `make lint`, and Lab 00 and the plans tell Roshan to type the rest. Confidence: high (read from
> the Makefile; no target was run). `SHELL := /bin/bash`; the default goal is `help`.

| Target | Does | Needs | Reads `.env`? |
|---|---|---|---|
| `help` | lists targets from their `##` comments | | no |
| `sync` | `uv sync --locked --all-extras` | | no |
| `lint` | `ruff check services scripts infra migrations evals`, then `mypy --strict` on services, scripts/dev, ops, tracking, the guardrails module, `evals/chat` and `evals/screen` | sync | no |
| `test` | `pytest -q`, then `scripts/dev/spec_coverage.py` | sync | no (database tests skip without Postgres) |
| `hooks` | installs the pre-commit and commit-msg hooks | | no |
| `secrets-scan` | `gitleaks git --config .gitleaks.toml --redact` over the whole history; fails if gitleaks is missing | gitleaks | no |
| `sandboxes` | read-only access proof for Jira, ServiceNow, Slack, Foundry (`check_sandboxes.py`); and, only once their settings are real, that the executor's Jira bot sees its project and its ServiceNow user reads `change_request` (GET only, SPEC-007-R15) | `.env` | yes, in Python |
| `db-up` | `docker compose up -d --wait postgres` | Docker, `.env` | compose reads it |
| `db-down` | `docker compose down` (the volume stays) | Docker | no |
| `migrate` | `alembic upgrade head` as the owner | `db-up` | in Python |
| `db-roles` | `scripts/ops/db_roles.py` (K2): the five roles, and LangGraph's checkpoint tables in schema `agent`, after every `migrate` | `migrate` | in Python |
| `load` | `uv run python -m thalam_collector load evals/company`: loads the company folder as `thalam_loader` in one transaction; on any problem it writes nothing. Output is counts, names and warnings only (K7) | `db-roles` | in Python |
| `ask` | `uv run python -m thalam_shared.ask $Q`, e.g. `make ask Q="before cart-api 2.3"`: answers from Postgres as `thalam_reader` at REPEATABLE READ (K8 rule 6). `Q` reaches the recipe as an environment variable and is only split into words; an empty `Q` prints usage and exits 2 | `load` | in Python |
| `chat` | `uv run python -m thalam_agent "$Q"`: the read-only chat agent (SPEC-003). Unlike `ask`, the whole of `Q` is **one** argument, read as a question; with no `Q` it opens a conversation (an empty line ends it). Runs as `thalam_agent`, reads the Jira sandbox with the read token, asks the local model; with `LLM_HOSTED_ROUTES=pick` the pick step goes to Claude on Foundry first (SPEC-004: capped at `LLM_MONTHLY_TOKEN_BUDGET_USD`, falls back to the local model with one line saying why, never the phrase step). Writes a `model_call` row per model call and, with Langfuse keys set, one trace. Prints the facts, then `Model summary: ...` if the guard keeps it. Exit codes: 0 answered; 1 the model or Postgres is unavailable, or a step could not be recorded (so nothing is shown); 2 bad input or a missing setting | `load`, Ollama with `LLM_LOCAL_MODEL` pulled, `.env` | in Python |
| `evals` | `uv run pytest evals/chat -ra`: the real model against 29 golden questions and 14 injection cases (SPEC-003-R14, SPEC-006-R10, SPEC-007-R13). About 12 to 22 minutes on a CPU. Reads the fixture company from files, so no Postgres and no Jira: only Ollama. Also reports 14 unseen questions (never marked). A missing model fails when `THALAM_REQUIRE_MODEL=1` and skips otherwise. `THALAM_EVAL_HOSTED=1` (environment only, never in CI, spends money, needs `make foundry-up`) sends the pick to Claude instead (SPEC-004-R13) | `sync`, Ollama with `granite4:3b` | no (the two `LLM_LOCAL_*` names, if set in the environment; with `THALAM_EVAL_HOSTED=1`, the Foundry names too) |
| `screen-models` | `scripts/ops/fetch_screen_models.py`: downloads the input screen's two models at the commits pinned in `services/agent/thalam_agent/screen/models.json` into `SCREEN_MODEL_DIR` (default `.models/screen`, git-ignored), weights and tokenizer only. Needs the network once and no token; the agent loads them from disk afterwards and never downloads (SPEC-005-R9) | `sync` | no |
| `web` | `python -m thalam_gateway`: serves the chat page and `/api/ask` on `127.0.0.1:8000` only, loading the input screen once before it listens. Needs `.env` (Entra, allow-list) and `make db-up` (SPEC-005) | `sync` | no |
| `web-build` | `cd web && npm ci && npm run build`: installs the chat page from `web/package-lock.json` and builds static files to `web/dist` (git-ignored). Needs Node 22 or later; Node is a build tool only (SPEC-005-R15) | none | no |
| `web-test` | `cd web && npm test`: the page's escaping and stream-reader tests (SPEC-005-R12) | none | no |
| `snow-seed` | `scripts/dev/snow_seed.py`: creates one change request per fixture release in the ServiceNow **sandbox**, from `evals/company/servicenow/changes.json`, with the seed user; refuses any host that is not an https `.service-now.com` instance; idempotent by `correlation_id` (SPEC-006-R5). The only ServiceNow write before Phase 3 | `.env` (`SERVICENOW_BASE_URL`, `SERVICENOW_SEED_*`) | no |
| `snow-check` | `scripts/dev/snow_check.py`: compares the instance with that file (state, approval, risk, type, short description) using the read user, GET only. Exit 0 matches; 1 differences or ServiceNow unreachable; 2 a setting missing | `.env` (`SERVICENOW_READ_*`) | no |
| `kb-load` | `scripts/dev/kb_load.py`: makes Thalam's index, one search-index knowledge source and one knowledge base (minimal effort, no model) in Foundry IQ from `evals/company/knowledge/*.md`, with the admin key; idempotent (SPEC-006-R7) | `.env` (`SEARCH_ENDPOINT`, `SEARCH_ADMIN_KEY`) and the service from `guardrails-apply` | no |
| `kb-check` | `scripts/dev/kb_check.py`: retrieves a known passage with the query key and shows that a write with it is refused. Exit 0 both pass | `.env` (`SEARCH_QUERY_KEY`) | no |
| `proposals` | `scripts/dev/decide.py list`: the open proposals with their number, release, policy class and age, as `thalam_approver`. `ALL=1` lists every recent one, with its decision and outcome. Reads only; prints names from our own vocabulary and the validated release, never outside text (SPEC-007-R6) | `db-roles` | in Python |
| `decide` | `make decide ID=12 VERDICT=approve REASON="checked scope"`: writes one `decision` row as `thalam_approver`. `VERDICT` is `approve` or `deny`; `REASON` is optional, flattened and capped at 200 characters. The three values reach the recipe as quoted environment variables. A `refused`, expired or already-decided proposal is refused, not appended. Missing `ID` or `VERDICT` prints usage and exits 2 (SPEC-007-R6) | `db-roles` | in Python |
| `executor` | `EXECUTOR_MODE=dry-run python -m thalam_executor`: one pass as `thalam_executor`. For every approved, unexpired, still-`ask` proposal it records `would_do` rows and **calls nothing**; the proposal stays open. Without `--loop` it exits when the pass is done (SPEC-007-R8) | `db-roles` | in Python |
| `executor-live` | the same with `EXECUTOR_MODE=live`: **writes** one Jira version and one ServiceNow change per approved proposal, each idempotent by name and by `correlation_id`. Roshan's go before the first run, and it is in `.claude/settings.json`'s `ask` list (SPEC-007-R9) | `executor`, `.env` (`JIRA_WRITE_*`, `SERVICENOW_WRITE_*`) | in Python |
| `executor-watch` | `EXECUTOR_MODE=live python -m thalam_executor --watch`: **writes**, like `executor-live`, but a pass every `EXECUTOR_WATCH_SECONDS` (15) until Ctrl+C, so an approval in Slack becomes a Jira version and a ServiceNow change within seconds. Refuses to start in dry-run. Roshan's go before it runs; in `.claude/settings.json`'s `ask` list (SPEC-008-R10) | `.env` (`JIRA_WRITE_*`, `SERVICENOW_WRITE_*`) | in Python |
| `retention` | `python -m thalam_shared.retention`: a **dry run** of the purge as `thalam_purger`. Prints what would be replaced or deleted (question text and chat state past `RETENTION_TEXT_DAYS`; audit rows and the proposal chain past `RETENTION_RECORD_DAYS`) and changes nothing. The real purge is `--apply`, run by the chart's daily CronJob and by `staging-down` and `staging-restore` (SPEC-019-R8) | `db-roles` | in Python |
| `approver` | `python -m thalam_approver`: the Slack approver as `thalam_approver`. Posts a card for each open proposal in `SLACK_CHANNEL_ID`, a reminder, a louder message and an expiry, and turns an allowed person's click into a decision. Outbound only (Socket Mode), opens no port. Posts to a real Slack channel, so it is in the `ask` list (SPEC-008-R1) | `.env` (`SLACK_*`, `THALAM_APPROVER_PASSWORD`) | in Python |
| `seed-evidence` | `python -m thalam_checker.seed` as `thalam_loader`: loads `evals/company/evidence.yaml` into `release_evidence`, append-only and idempotent. The evidence is **seeded**, and every report says so (SPEC-009-R3) | `db-roles` | in Python |
| `check` | `make check COMPONENT=payments-gw VERSION=3.3.0`: runs the twelve checks as `thalam_checker`, writes one `check_run` and twelve `check_result` rows in one transaction and prints the report in fixed words. Exit 0 go, 1 no-go, 2 bad input, 3 Postgres unreachable. Reads Jira and ServiceNow read-only; writes only its own two tables (SPEC-009-R8) | `db-roles`, `.env` | in Python |
| `seed-notes-sources` | `python -m thalam_noter.seed` as `thalam_loader`: loads `evals/company/prs.yaml` into `release_fact`, append-only and idempotent. The pull requests are **seeded**, and every draft says so (SPEC-010-R1) | `db-roles` | in Python |
| `notes` | `make notes COMPONENT=payments-gw VERSION=3.2.1`: reads the release's facts (Jira read-only, the seeded pull requests), asks the **local** model for the wording, checks every line against its cited facts in code, replaces any refused line with a template line, and stores one draft in three audiences as `thalam_noter`. Exit 0 stored, 2 bad input or a missing setting, 3 Postgres unreachable. Publishes nothing (SPEC-010-R11) | `db-roles`, `.env`, a running local model | in Python |
| `calendar` | `python -m thalam_noter.feed`: writes `thalam-calendar.ics` (git-ignored; RFC 5545, all-day events for releases in flight, freezes and blackouts) and prints this week's digest, reading the graph as `thalam_noter`. Writes nothing to Postgres (SPEC-010-R11, R12, R13) | `db-roles` | in Python |
| `fake-service` | `scripts/dev/fake_service.py`: a stand-in service publishing request, error, latency and saturation metrics on `127.0.0.1:9100` until Ctrl+C; `POST /degrade` and `POST /recover` change them (SPEC-011-R1) | `sync` | no |
| `watch-up` | `docker compose --profile watch up -d --wait prometheus`: Prometheus on `127.0.0.1:9090`, scraping the stand-in every 5 s. Off unless asked for (SPEC-011-R1) | Docker | compose reads it |
| `deploy` | `make deploy COMPONENT=.. VERSION=..`: the stand-in for CD. As `thalam_loader`, records a deployment of a `change_approved` release and moves it to `deploying` then `verifying`. Exit 0 recorded, 2 bad input or not deployable, 3 Postgres (SPEC-011-R2) | `db-roles` | in Python |
| `watch` | `make watch COMPONENT=.. VERSION=..`: waits for the window after the last deployment, reads Prometheus, decides in code and, unless unknown, files a close proposal as `thalam_watcher`. Exit 0 healthy, 1 degraded, 2 bad input or nothing to watch, 3 Postgres, 4 unknown (SPEC-011-R7) | `db-roles`, `watch-up`, a metrics source | in Python |
| `opa-install` | `scripts/ops/opa_install.py`: downloads the OPA release pinned in `scripts/ops/opa.json` into `.tools/` (git-ignored) and checks its SHA-256 before it is used; the pin is part of the repo, so the policy always runs on the same engine (SPEC-007-R4) | network once | no |
| `policy-test` | `scripts/ops/policy_test.py`: `opa test policy/`, the Rego unit tests for `policy/policy.rego` (SPEC-007-R4). CI runs it too | `opa-install` | no |
| `jira-csv` | `scripts/dev/jira_csv.py`: writes `build/jira-import.csv` (git-ignored) from `evals/company/jira/search.json` and `evals/chat/jira_descriptions.yaml`: 14 issues, their keys, one fix version, statuses mapped to Jira's default workflow, and one planted instruction on CHK-215. Roshan imports it by hand (Lab 02) | | no |
| `jira-check` | `scripts/dev/jira_check.py`: compares the sandbox with that file (status, summary, description) using the read token, GET only. Exit codes: 0 matches; 1 differences or Jira unreachable; 2 a setting is missing | `.env` | in Python |
| `guardrails-plan` | `tf.py plan`: changes nothing | az login, `.env` | in Python |
| `guardrails-apply` | `tf.py apply`: **creates Azure resources, Roshan's go** | a saved plan | in Python |
| `foundry-up` | `foundry_park.py up`: creates the Claude deployment only if every guardrail holds | | in Python |
| `foundry-down` | `foundry_park.py down`: deletes every deployment on the account (always allowed) | | in Python |
| `foundry-status` | up or parked | | in Python |
| `azure-sweep` | `azure_sweep.py $(ARGS)`: read-only exit gate, fails on anything billable left behind | | in Python |
| `vault-push` | `vault_push.py`: copies the VM's listed settings from `.env` to Key Vault; **sends secrets to Azure**; no write token is on the list (SPEC-012-R8) | az login, the vault | in Python |
| `staging-up` | `staging.py up`: **creates the billed staging VM**, only if every guardrail holds and the image named in git on `main` verifies as built there (SPEC-014-R6, ACR-015, ACR-016); safe to repeat (SPEC-012-R3) | `vault-push`, a digest on `main`, an SSH key | in Python |
| `staging-down` | `staging.py down`: **first saves the database to `backups/` on the laptop and refuses to delete if that fails**; `FLAGS=--no-dump` deletes without a save (SPEC-016, ACR-017). Then destroys the session's Terraform root only (ADR-0025 decision 6); six more below with ACR-014 (ARCH-2.11), 59 in all | az login | in Python |
| `staging-run` | `staging_run.py`: one Job on the VM (`JOB=check\|notes\|deploy\|watch`, or `JOB=retention`, which needs no component or version and runs the purge), its log and exit code (SPEC-013-R8) | the VM up, the SSH key | in Python |
| `staging-degrade`, `staging-recover` | the VM's fake service, unhealthy and healthy again (SPEC-013-R9) | the VM up | in Python |
| `staging-records` | `staging_records.py`: dumps the proposal, decision, execution, outcome and audit tables to a folder outside the repository (SPEC-013-R10) | the VM up | in Python |
| `staging-restore` | `staging_backup.py restore`: puts the newest (or `--name`) saved database on the running VM as the database's own admin role; refuses a dump that does not match its record or a database that already has rows unless `--replace` (SPEC-016-R5, R6, ACR-017) | the VM up, a dump in `backups/` | in Python |
| `staging-verify` | `staging_verify.py`: checks Flux, the pods, the running digest and its signature, and writes `deploy/records/<digest>.json` only if all pass (SPEC-015-R6, ACR-016) | the VM up, `gh` login | in Python |
| `promote` | `promote.py`: opens the pull request that moves the passed digest and commit to prod; refuses without a pass record and a verifying signature; never merges (SPEC-015-R7, ACR-016) | a pass record, `gh` login | in Python |
| `prod-up` | `staging.py prod-up`: **creates the billed VM as prod**, running the promoted digest and commit; same guardrails and signature check; refuses while a staging VM exists (SPEC-015-R9, ACR-016) | a merged promotion, `vault-push`, an SSH key | in Python |
| `staging-live` | `staging_live.py live`: **copies the write settings to the vault and makes the VM's executor live**; asks first (ADR-0026) | the VM up, az login | in Python |
| `staging-dry` | `staging_live.py dry`: executor back to dry-run, write secret and vault entries deleted; safe to repeat | az login | in Python |
| `dashboard` | `dashboard.py`: rebuild `docs/dashboard.html` | | no |
| `dashboard-azure` | read Azure again (read-only), then rebuild | az login | no |

## Rules that hold

1. The Makefile never sources `.env` into a shell (K3). Scripts read the names they need.
2. Targets that create or delete cloud resources (`guardrails-apply`, `foundry-up`) are in
   `.claude/settings.json`'s `ask` list; `foundry-down`, `azure-sweep`, `guardrails-plan` are allowed.
3. `.claude/settings.json` also allows and asks for targets the Makefile does not have
   (`up`, `down`, `nuke`, `lab-up`): stale, see the drift report.

Nothing is planned any more: `load` joined with ACR-001, `ask` with ACR-002 and the four above with ACR-004. `make` turns any
recipe failure into its own exit 2, so a script's exit code (such as `ask`'s 3) is read from the
direct command, not from `make`.

## Change rule

Renaming or removing a target is an ACR; adding one is free. CI depends on `lint` and on
`uv sync --locked --all-extras` by name.
