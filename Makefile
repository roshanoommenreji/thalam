SHELL := /bin/bash
.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\nThalam - make targets\n\n"} /^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

.PHONY: sync
sync: ## Install exactly what uv.lock says into .venv (what CI uses)
	uv sync --locked --all-extras

.PHONY: lint
lint: ## ruff + mypy --strict (SPEC-001-R4)
	uv run ruff check services scripts infra migrations evals
	uv run mypy services scripts/dev scripts/ops scripts/tracking infra/modules/azure-guardrails evals/chat evals/screen evals/redteam

.PHONY: test
test: ## pytest, then the spec coverage table (SPEC-001-R8)
	uv run pytest -q
	uv run python scripts/dev/spec_coverage.py

.PHONY: proposals
proposals: ## List the open proposals (`ALL=1` for every recent one) (SPEC-007-R6)
	uv run python scripts/dev/decide.py list $(if $(ALL),--all,)

# Like `ask`, the values reach the recipe as environment variables, quoted, never parsed by the shell.
.PHONY: decide
decide: ## Decide a proposal: make decide ID=12 VERDICT=approve REASON="checked scope" (SPEC-007-R6)
	@test -n "$$ID" -a -n "$$VERDICT" || { echo 'usage: make decide ID=12 VERDICT=approve|deny [REASON="..."]'; exit 2; }
	@uv run python scripts/dev/decide.py decide "$$ID" "$$VERDICT" --reason "$$REASON"

.PHONY: executor
executor: ## One executor pass, DRY-RUN: records what it would do, calls nothing (SPEC-007-R8)
	EXECUTOR_MODE=dry-run uv run python -m thalam_executor

.PHONY: executor-live
executor-live: ## One executor pass, LIVE: writes to Jira and ServiceNow. Ask Roshan first (SPEC-007-R8)
	@echo "LIVE: this writes to the Jira and ServiceNow sandboxes"
	EXECUTOR_MODE=live uv run python -m thalam_executor

.PHONY: executor-watch
executor-watch: ## Run the executor LIVE every ~15 s until Ctrl+C. Ask Roshan first (SPEC-008-R10)
	@echo "LIVE and watching: this writes to the Jira and ServiceNow sandboxes"
	EXECUTOR_MODE=live uv run python -m thalam_executor --watch

.PHONY: seed-evidence
seed-evidence: ## Load the seeded CI, scan, image, SBOM and rollback evidence (SPEC-009-R3)
	uv run python -m thalam_checker.seed

# Like `decide`, the values reach the recipe as environment variables, quoted.
.PHONY: check
check: ## Run the readiness gate: make check COMPONENT=payments-gw VERSION=3.3.0 (SPEC-009-R8)
	@test -n "$$COMPONENT" -a -n "$$VERSION" || { echo 'usage: make check COMPONENT=payments-gw VERSION=3.3.0'; exit 2; }
	@uv run python -m thalam_checker "$$COMPONENT" "$$VERSION"

.PHONY: seed-notes-sources
seed-notes-sources: ## Load the seeded merged pull requests behind the release notes (SPEC-010-R1)
	uv run python -m thalam_noter.seed

# Like `check`, the values reach the recipe as environment variables, quoted.
.PHONY: notes
notes: ## Draft a release's notes, stored with cites: make notes COMPONENT=payments-gw VERSION=3.2.1 (SPEC-010-R11)
	@test -n "$$COMPONENT" -a -n "$$VERSION" || { echo 'usage: make notes COMPONENT=payments-gw VERSION=3.2.1'; exit 2; }
	@uv run python -m thalam_noter "$$COMPONENT" "$$VERSION"

.PHONY: calendar
calendar: ## Write thalam-calendar.ics (iCal) and print this week's digest (SPEC-010-R11)
	uv run python -m thalam_noter.feed $(if $(CHANGES),--change-windows)

.PHONY: approver
approver: ## Run the Slack approver: cards, reminders, clicks. Ask Roshan first (SPEC-008-R1)
	uv run python -m thalam_approver

.PHONY: retention
retention: ## A dry run of the purge: what would go, nothing changed (SPEC-019-R8)
	uv run python -m thalam_shared.retention

.PHONY: dora
dora: ## DORA's four metrics per team over the last 28 days, read-only (SPEC-022-R6)
	uv run python -m thalam_shared.dora

.PHONY: access-review
access-review: ## What ends soon and what has no end date, from docs/security/access-review.md (SPEC-020-R5)
	uv run python scripts/ops/access_review.py

.PHONY: opa-install
opa-install: ## Fetch the pinned OPA binary into .tools/, checksum-verified (SPEC-007-R4)
	uv run python scripts/ops/opa_install.py

.PHONY: policy-test
policy-test: ## The Rego tests for policy/policy.rego (SPEC-007-R4)
	uv run python scripts/ops/policy_test.py

.PHONY: hooks
hooks: ## Install the pre-commit and commit-msg hooks
	bash scripts/dev/install-hooks.sh

.PHONY: secrets-scan
secrets-scan: ## gitleaks over the whole history
	@command -v gitleaks >/dev/null || { echo "gitleaks is not installed (see docs/labs/00-foundations.md)"; exit 1; }
	gitleaks git --config .gitleaks.toml --redact --no-banner .

.PHONY: sandboxes
sandboxes: ## Prove read-only access to every sandbox (reads .env; SPEC-001-R10..R13)
	uv run python scripts/dev/check_sandboxes.py

.PHONY: db-up
db-up: ## Start Postgres in Docker on 127.0.0.1 (SPEC-002-R1; compose reads .env)
	docker compose up -d --wait postgres

.PHONY: db-down
db-down: ## Stop Postgres; its data volume stays (docker compose down -v would drop it)
	docker compose down

.PHONY: migrate
migrate: ## Apply the migrations as the owner, then run `make db-roles` (SPEC-002-R2)
	uv run alembic upgrade head

.PHONY: db-roles
db-roles: ## Create or update the three database roles, after every migrate (SPEC-002-R3, SPEC-003-R10)
	uv run python scripts/ops/db_roles.py

.PHONY: load
load: ## Load the fixture company as thalam_loader; writes nothing on any problem (SPEC-002-R4..R7)
	uv run python -m thalam_collector load evals/company

# Q reaches the recipe as an environment variable (make exports what is set on its command line),
# so the shell only splits it into words: it never parses a `;` or a `$(...)` typed into it.
# `make` itself exits 2 whenever a recipe fails, so read the exit codes (0, 1, 2, 3) from
# `uv run python -m thalam_shared.ask ...` directly.
.PHONY: ask
ask: ## Ask the release graph, e.g. make ask Q="before cart-api 2.3" (SPEC-002-R12)
	@test -n "$$Q" || { echo 'usage: make ask Q="before cart-api 2.3"'; exit 2; }
	@set -f; uv run python -m thalam_shared.ask $$Q

# Unlike `ask`, the whole of Q is one argument: the agent reads it as a question, not as words.
.PHONY: chat
chat: ## Chat with the read-only agent, e.g. make chat Q="what is going out next week?" (SPEC-003-R1)
	@uv run python -m thalam_agent "$$Q"

.PHONY: shield-record
shield-record: ## Record the cloud shield's verdict for each screen-eval question (SPEC-024-R5); about 160 free-tier records
	uv run python scripts/ops/record_shield_verdicts.py

.PHONY: screen-models
screen-models: ## Download the input screen's two models at their pinned revisions (SPEC-005-R9)
	uv run python scripts/ops/fetch_screen_models.py

.PHONY: web-build
web-build: ## Install the chat page from its lock file and build it to web/dist (SPEC-005-R15)
	cd web && npm ci && npm run build

.PHONY: web-test
web-test: ## Run the chat page's tests (SPEC-005-R12)
	cd web && npm test

.PHONY: web
web: ## Serve the web chat on 127.0.0.1:8000 after `make web-build` (SPEC-005)
	uv run python -m thalam_gateway

.PHONY: evals
evals: ## Run the real local model against the golden and injection cases (SPEC-003-R14)
	uv run pytest evals/chat evals/screen evals/redteam -ra

.PHONY: jira-csv
jira-csv: ## Write build/jira-import.csv from the fixtures (SPEC-003-R12)
	uv run python scripts/dev/jira_csv.py

.PHONY: snow-seed
snow-seed: ## Create the fixture changes in the ServiceNow sandbox, seed user only (SPEC-006-R5)
	uv run python scripts/dev/snow_seed.py

.PHONY: snow-check
snow-check: ## Compare the ServiceNow sandbox with the fixtures, read user only (SPEC-006-R5)
	uv run python scripts/dev/snow_check.py

.PHONY: kb-load
kb-load: ## Build the Foundry IQ knowledge base from the policy files, admin key only (SPEC-006-R7)
	uv run python scripts/dev/kb_load.py

.PHONY: kb-check
kb-check: ## Retrieve with the query key and prove it cannot write (SPEC-006-R7)
	uv run python scripts/dev/kb_check.py

.PHONY: jira-check
jira-check: ## Compare the Jira sandbox with the fixtures, read token only (SPEC-003-R12)
	uv run python scripts/dev/jira_check.py

# ─── Azure guardrails (ADR-0014). Nothing below reads .env as shell; see scripts/ops/tf.py ───

.PHONY: guardrails-plan
guardrails-plan: ## Plan the Azure guardrails with Terraform; changes nothing (SPEC-001-R15, R16)
	uv run python scripts/ops/tf.py plan

.PHONY: guardrails-apply
guardrails-apply: ## Apply the saved plan; CREATES Azure resources (Roshan's go)
	uv run python scripts/ops/tf.py apply

.PHONY: foundry-up
foundry-up: ## Create the Claude deployment, only if every guardrail holds (SPEC-001-R14)
	uv run python scripts/ops/foundry_park.py up

.PHONY: foundry-down
foundry-down: ## Park it: delete every deployment on the Foundry account (SPEC-001-R14)
	uv run python scripts/ops/foundry_park.py down

.PHONY: foundry-status
foundry-status: ## Up or parked
	uv run python scripts/ops/foundry_park.py status

.PHONY: vault-push
vault-push: ## Copy the VM's settings from .env to Key Vault; sends secrets to Azure (SPEC-012-R8)
	uv run python scripts/ops/vault_push.py

.PHONY: staging-up
staging-up: ## CREATES the billed staging VM, only if every guardrail holds (SPEC-012-R3)
	uv run python scripts/ops/staging.py up

.PHONY: staging-verify
staging-verify: ## Check the running staging and record that its image passed (SPEC-015-R6)
	uv run python scripts/ops/staging_verify.py

.PHONY: promote
promote: ## Open the pull request that moves what passed staging to prod; never merges (SPEC-015-R7)
	uv run python scripts/ops/promote.py

.PHONY: prod-up
prod-up: ## CREATES the billed VM as prod, running what was promoted (SPEC-015-R9)
	uv run python scripts/ops/staging.py prod-up

.PHONY: staging-down
staging-down: ## Save the database to backups/, then delete the VM; FLAGS=--no-dump skips the save (SPEC-012-R3, SPEC-016)
	uv run python scripts/ops/staging.py down $(FLAGS)

.PHONY: staging-restore
staging-restore: ## Put the newest saved database on the running VM; FLAGS="--name X --replace" (SPEC-016-R5)
	uv run python scripts/ops/staging_backup.py restore $(FLAGS)

# Like `check`, the values reach the recipe as environment variables, quoted.
.PHONY: staging-run
staging-run: ## A job on the VM: make staging-run JOB=check COMPONENT=payments-gw VERSION=3.3.0 (SPEC-013-R8)
	@test -n "$$JOB" || { echo 'usage: make staging-run JOB=check|notes|deploy|watch COMPONENT=.. VERSION=.. [WINDOW=2], or JOB=retention'; exit 2; }
	@test "$$JOB" = retention -o \( -n "$$COMPONENT" -a -n "$$VERSION" \) || { echo 'usage: make staging-run JOB=check|notes|deploy|watch COMPONENT=.. VERSION=.. [WINDOW=2]'; exit 2; }
	@uv run python scripts/ops/staging_run.py "$$JOB" "$$COMPONENT" "$$VERSION" --window "$$WINDOW"

.PHONY: staging-degrade
staging-degrade: ## Make the VM's fake service unhealthy: [COMPONENT=payments-gw] (SPEC-013-R9)
	@uv run python scripts/ops/staging_run.py degrade "$$COMPONENT"

.PHONY: staging-recover
staging-recover: ## Make the VM's fake service healthy again (SPEC-013-R9)
	@uv run python scripts/ops/staging_run.py recover

.PHONY: staging-records
staging-records: ## Copy proposals, decisions and outcomes off the VM, outside the repo (SPEC-013-R10)
	uv run python scripts/ops/staging_records.py

.PHONY: staging-live
staging-live: ## Write tokens to the vault and the VM's executor LIVE. Ask Roshan first (SPEC-013-R4)
	uv run python scripts/ops/staging_live.py live

.PHONY: staging-dry
staging-dry: ## Executor back to dry-run; write tokens removed from the VM and the vault (SPEC-013-R4)
	uv run python scripts/ops/staging_live.py dry

.PHONY: azure-sweep
azure-sweep: ## Read-only exit gate: fails on anything billable left behind (SPEC-001-R17)
	uv run python scripts/ops/azure_sweep.py $(ARGS)

# ─── The dashboard: a generated mirror of the repo (Definition of Done item 9) ───

.PHONY: dashboard
dashboard: ## Rebuild docs/dashboard.html from ROADMAP.md, specs, labs, ADRs, git and saved copies
	uv run python scripts/tracking/dashboard.py

.PHONY: dashboard-azure
dashboard-azure: ## Read this month's spend and the deployment's state again (read-only), then rebuild
	uv run python scripts/tracking/dashboard.py --azure

.PHONY: fake-service
fake-service: ## The stand-in service that publishes metrics on 127.0.0.1:9100, until Ctrl+C (SPEC-011-R1)
	uv run python scripts/dev/fake_service.py

.PHONY: watch-up
watch-up: ## Start Prometheus on 127.0.0.1:9090 (stop: docker compose --profile watch stop prometheus)
	docker compose --profile watch up -d --wait prometheus

.PHONY: deploy
deploy: ## Stand-in for CD: make deploy COMPONENT=payments-gw VERSION=3.2.0 (SPEC-011-R2)
	@test -n "$$COMPONENT" -a -n "$$VERSION" || { echo 'usage: make deploy COMPONENT=payments-gw VERSION=3.2.0'; exit 2; }
	@uv run python -m thalam_watcher.deploy "$$COMPONENT" "$$VERSION"

.PHONY: watch
watch: ## Watch the last deployment and file a close: make watch COMPONENT=.. VERSION=.. (SPEC-011-R7)
	@test -n "$$COMPONENT" -a -n "$$VERSION" || { echo 'usage: make watch COMPONENT=payments-gw VERSION=3.2.0'; exit 2; }
	@uv run python -m thalam_watcher "$$COMPONENT" "$$VERSION"
