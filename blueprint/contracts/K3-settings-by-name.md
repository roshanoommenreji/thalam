# K3: settings by name (`.env` and the environment)

> **Live: frozen from day one.** Approved at G-truth (PR #26); chat names added by ACR-004 (ARCH-2.1), the hosted and tracing names by ACR-005 (ARCH-2.2), the web chat and screen names by ACR-006 (ARCH-2.3), the ServiceNow and knowledge names by ACR-007 (ARCH-2.4), the proposal and executor names by ACR-008 (ARCH-2.5), the Slack approval names by ACR-009 (ARCH-2.6), the readiness names by ACR-010 (ARCH-2.7), the notes names by ACR-011 (ARCH-2.8). Provider: C02 `release-store`
> (`services/shared/thalam_shared/env.py`), plus `.env.example`, which is the list of every name.
> Confidence: high. No `.env` was opened: only the code and `.env.example` were read.

`setting(name, env_file=ENV_FILE) -> str`:
1. returns `os.environ[name]` when it is non-empty;
2. else reads `.env` at the repo root (UTF-8 with or without a BOM), parses `KEY=value` lines
   (optional `export `, quotes, a trailing ` # comment`), and returns that one name only;
3. else raises `MissingSetting(name)` (a `KeyError`; `args[0]` is the name). An empty value counts as unset.

Nothing sources `.env` into a shell. The Makefile never exports it. A caller asks for the names it needs.

## Names the code reads today

| Name | Reader | Meaning |
|---|---|---|
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `db.py`, `migrations/env.py`, `compose.yaml` | the owner connection |
| `THALAM_LOADER_PASSWORD`, `THALAM_READER_PASSWORD`, `THALAM_AGENT_PASSWORD` | `db.py`, `db_roles.py`, `thalam_agent/store.py` | K2 role passwords |
| `THALAM_APPROVER_PASSWORD`, `THALAM_EXECUTOR_PASSWORD` | `db.py`, `db_roles.py`, `scripts/dev/decide.py`, `thalam_executor/store.py` | the two roles ACR-008 adds (K2). Generated into the git-ignored `.env`, never printed |
| `THALAM_REQUIRE_DB` | `services/conftest.py` | `1` turns a skipped database test into a failure (CI sets it) |
| `THALAM_REQUIRE_MODEL` | `evals/chat/test_chat_evals.py` | `1` turns a missing local model into a failure instead of a skip (the `evals` job sets it) |
| `LLM_LOCAL_MODEL`, `LLM_LOCAL_BASE_URL` | `thalam_agent/__main__.py`, `evals/chat/test_chat_evals.py` (environment only, with defaults) | the Ollama model name (`granite4:3b`) and its address, for `make chat` |
| `JIRA_SANDBOX_CLOUD_ID`, `JIRA_SANDBOX_EMAIL`, `JIRA_READ_TOKEN` | `thalam_agent/__main__.py`, `scripts/dev/jira_check.py`, and below | the sandbox Jira, read only: `make chat` and `make jira-check` |
| `LLM_HOSTED_ROUTES`, `LLM_HOSTED_PROVIDER`, `LLM_HOSTED_MODEL`, `LLM_MONTHLY_TOKEN_BUDGET_USD`, `ANTHROPIC_FOUNDRY_RESOURCE`, `ANTHROPIC_FOUNDRY_API_KEY` | `thalam_agent/__main__.py`, `hosted.py`, `evals/chat/test_chat_evals.py` | the hosted pick (SPEC-004). `LLM_HOSTED_ROUTES` is empty or `pick` and nothing else; empty means no hosted call and none of the other five is read. `LLM_HOSTED_PROVIDER` must be `foundry-anthropic`. `LLM_MONTHLY_TOKEN_BUDGET_USD` must be above 0 and at most 10, or the agent exits 2. Resource name and key are never printed. `THALAM_EVAL_HOSTED=1` (environment only) points the live evals at it |
| `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_CLIENT_SECRET`, `WEB_ORIGIN`, `WEB_ALLOWED_USERS`, `WEB_SESSION_MINUTES`, `WEB_MAX_QUESTION`, `WEB_QUESTIONS_PER_MINUTE` | `thalam_gateway/settings.py` | the web chat (SPEC-005). The first three are the Entra app's tenant, client id and secret; `WEB_ORIGIN` is the address the browser uses (its host decides the redirect and the `Origin` check; `https` makes the cookie `Secure`). `WEB_ALLOWED_USERS` is comma-separated sign-in names or object ids, lower-cased; **empty or missing admits nobody**. The last three are limits with defaults (480, 1000, 10). None is ever printed, and none is in git |
| `SERVICENOW_BASE_URL`, `SERVICENOW_READ_USER`, `SERVICENOW_READ_PASSWORD` | `thalam_agent/sources.py`, `servicenow.py`, `scripts/dev/snow_check.py` | the agent's ServiceNow read (SPEC-006). The read user has `snc_read_only`. A missing or placeholder value means the `change` lookup says it is not configured |
| `SERVICENOW_SEED_USER`, `SERVICENOW_SEED_PASSWORD` | `scripts/dev/snow_seed.py` only | the one ServiceNow write, to seed the sandbox (`make snow-seed`). **No agent or gateway code may name them**; `test_agent_has_no_write_names.py` fails if one does |
| `SEARCH_ENDPOINT`, `SEARCH_QUERY_KEY` | `thalam_agent/sources.py`, `knowledge.py`, `scripts/dev/kb_check.py` | the agent's Foundry IQ read (SPEC-006). The query key is read only. A missing or placeholder value means the `policy` lookup says it is not configured |
| `SEARCH_ADMIN_KEY` | `scripts/dev/kb_load.py` only | builds the knowledge base (`make kb-load`). **No agent or gateway code may name it** (same test) |
| `SEARCH_SERVICE_NAME` | `scripts/ops/tf.py` | the Free-tier search service's name, passed to Terraform as `TF_VAR_search_name` (a resource name is its address, so it stays in `.env`) |
| `JIRA_WRITE_EMAIL`, `JIRA_WRITE_PROJECT`, `JIRA_WRITE_TOKEN` | `thalam_executor/__main__.py`, `jira_write.py`, `scripts/dev/check_sandboxes.py` | the executor's own Jira bot (SPEC-007): a scoped token that creates versions in one sandbox project, called through `api.atlassian.com` with `JIRA_SANDBOX_CLOUD_ID`. **No agent or gateway code may name them**; `test_agent_has_no_write_names.py` fails if one does. Optional in `make sandboxes`: skipped while a value is a placeholder |
| `SERVICENOW_WRITE_USER`, `SERVICENOW_WRITE_PASSWORD` | `thalam_executor/__main__.py`, `snow_write.py`, `scripts/dev/check_sandboxes.py` | the executor's ServiceNow user: may create `change_request` and nothing else; called at `SERVICENOW_BASE_URL`, which must be `https` and `*.service-now.com`. Same naming ban and same optional check |
| `EXECUTOR_MODE` | `thalam_executor/__main__.py` | `dry-run` (default; records `would_do`, calls nothing) or `live`; anything else is refused. `make executor-live` sets it for one run |
| `THALAM_PURGER_PASSWORD` | `db.py`, `db_roles.py` | the ninth role, `thalam_purger` (K2, SPEC-019-R7): `make retention` and the daily purge |
| `ALERT_WINDOW_MINUTES`, `ALERT_MIN_TURNS`, `ALERT_FAILURE_PERCENT`, `ALERT_REFUSAL_PERCENT`, `ALERT_DROPPED_PERCENT`, `ALERT_SLOW_SECONDS` | `thalam_approver/alerts.py` | where each app alert trips (SPEC-019-R2): window 15 minutes, 5 turns, 20 / 50 / 50 percent, 90 seconds. Put a line where it never trips to turn a rule off |
| `RETENTION_TEXT_DAYS`, `RETENTION_RECORD_DAYS` | `thalam_shared/retention.py` | how long chat text and chat state (30) and audit rows and the proposal chain (365) are kept. 0 is refused; the record clock may not be shorter than the text clock (SPEC-019-R6) |
| `PROPOSAL_EXPIRY_MINUTES` | `thalam_shared/proposals.py`, `thalam_agent/__main__.py`, `scripts/dev/decide.py`, `thalam_executor/store.py` | how long a filed proposal stays open: whole minutes, 1 to 1440, default 240. Read from the same setting by every reader, so none disagrees |
| `SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `SLACK_CHANNEL_ID` | `thalam_approver/__main__.py` | the Slack approver only (a test fails if any other service names a Slack token). Bot token: `chat:write`; app-level token: `connections:write` for Socket Mode. The channel is where cards go. `SLACK_BOT_TOKEN` is also read by `check_sandboxes.py` |
| `SLACK_APPROVERS` | `thalam_approver/__main__.py` | who may approve in Slack: `U123ABC=login,U456DEF=login+other-identity`. Each Slack user ID maps to the identity string `proposal.filed_by` holds (OS login for the terminal, Entra object id for the web chat; several joined by `+` count as one person for four-eyes). Empty or malformed admits nobody and says so at start |
| `APPROVAL_FOUR_EYES` | `thalam_approver/__main__.py`, `scripts/dev/decide.py` | `off` lets the filer decide their own proposal, and is honoured only when `THALAM_ENV` is `local`; anything else (or unset) keeps four-eyes on |
| `THALAM_ENV` | same | where this runs: `local` (or unset on a laptop), later `staging`, `prod`. Four-eyes cannot be turned off outside `local` |
| `APPROVAL_REMINDER_MINUTES`, `APPROVAL_ESCALATE_MINUTES` | `thalam_approver/__main__.py` | minutes after filing for the reminder (default 15) and the louder message (default 30). Both blank, or out of order or not under the expiry, give the defaults. The expiry is `PROPOSAL_EXPIRY_MINUTES` |
| `NOTES_MAX_AGE_MINUTES` | `thalam_shared/notes_age.py`, `thalam_agent/__main__.py`, `thalam_gateway/__main__.py` | how old a release-notes draft may be before it is shown as stale: whole minutes, 5 to 10080, default 1440. A value outside the range is refused, never widened. Judged by the database's clock |
| `THALAM_NOTER_PASSWORD` | `db.py`, `db_roles.py` | the seventh role (K2), `thalam_noter`. Generated into the git-ignored `.env`, never printed |
| `THALAM_WATCHER_PASSWORD` | `db.py`, `db_roles.py` | the eighth role (K2), `thalam_watcher`. Generated into the git-ignored `.env`, never printed |
| `PROMETHEUS_URL` | `thalam_watcher/__main__.py`, `signals.py` | where the watch reads metrics; default `http://127.0.0.1:9090`. Only an `http` address on loopback, or on the chart's `prometheus` Service name (the VM's watch job), is accepted |
| `WATCH_WINDOW_MINUTES` | `thalam_watcher/__main__.py` | the minutes compared before and after a deployment: whole minutes, 2 to 1440, default 15. A value outside the range is refused |
| `KEY_VAULT_NAME` | `scripts/ops/tf.py`, `vault_push.py`, `staging.py` | the Key Vault's name, which is its address, so it stays in `.env` (SPEC-012) |
| `STAGING_SSH_FROM` | `scripts/ops/staging.py` | the one address (`x.x.x.x/32`) that may SSH to the staging VM; anything wider is refused |
| `STAGING_SSH_KEY` | `scripts/ops/staging.py` | the SSH key pair's path (default `~/.ssh/thalam_staging`); the image digest is in `deploy/apps/staging/release.yaml`, not a setting (SPEC-015, ACR-016) |
| `STAGING_RECORDS_DIR` | `scripts/ops/staging_records.py` | where the VM's records are copied (default `~/thalam-records`); a folder inside the repository is refused (SPEC-013) |
| `STAGING_BACKUP_DIR` | `scripts/ops/staging_backup.py` | where `staging-down` saves the database (default `<repo>/backups/`, git-ignored); any other folder inside the repository is refused (SPEC-016) |
| `THALAM_CHECKER_PASSWORD` | `db.py`, `db_roles.py` | the sixth role (K2), `thalam_checker`. Generated into the git-ignored `.env`, never printed |
| `READINESS_MAX_AGE_MINUTES` | `thalam_shared/proposals.py`, `thalam_agent/__main__.py`, `thalam_gateway/__main__.py`, `thalam_executor/__main__.py` | how old a readiness run may be and still back a go: whole minutes, 5 to 1440, default 60. A value outside the range is refused, never widened. Judged by the database's clock (`proposal.at - check_run.at`) |
| `EXECUTOR_WATCH_SECONDS` | `thalam_executor/__main__.py` | the pause between passes of `make executor-watch`: whole seconds 5 to 120, default 15 |
| `SCREEN_MODEL_DIR` | `thalam_agent/screen/load.py`, `scripts/ops/fetch_screen_models.py` | where the input screen's two models live (default `.models/screen`) |
| `SHIELD_ENDPOINT`, `SHIELD_KEY` | `thalam_agent/screen/load.py` | the cloud second opinion on injection (Azure AI Content Safety, Prompt Shields; SPEC-024). Both empty means off and the screen runs on its local checks alone. The key is a secret: never in git, never logged |
| `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | `thalam_agent/tracing.py` | traces. Export is on only when the host is `https` and both keys are real; a missing or placeholder value means no tracing and no error |
| `JIRA_SANDBOX_CLOUD_ID`, `JIRA_SANDBOX_EMAIL`, `JIRA_READ_TOKEN`, `SERVICENOW_BASE_URL`, `SERVICENOW_READ_USER`, `SERVICENOW_READ_PASSWORD`, `SLACK_BOT_TOKEN`, `ANTHROPIC_FOUNDRY_RESOURCE`, `ANTHROPIC_FOUNDRY_API_KEY`, `LLM_HOSTED_MODEL` | `scripts/dev/check_sandboxes.py` | read-only sandbox checks |
| `ANTHROPIC_FOUNDRY_RESOURCE`, `LLM_HOSTED_MODEL`, `THALAM_ALERT_EMAIL`, `CLAUDE_ORGANIZATION_NAME`, `CLAUDE_COUNTRY_CODE`, `CLAUDE_INDUSTRY` | `scripts/ops/foundry_park.py`, `tf.py` | Azure guardrails; `tf.py` passes them to Terraform as `TF_VAR_*`, and `ARM_SUBSCRIPTION_ID` comes from `az account show` |

`.env.example` also lists names nothing reads yet (`OTEL_*`): placeholders for
phases not built. They stay in the file; they are not part of the live contract until code reads them.

## Rules that hold

1. `.env` is gitignored; `.env.example` holds placeholders only. No real address, tenant, account or
   token in any committed file (CLAUDE.md rule 6; gitleaks enforces it).
2. A value is never printed. `database_url` builds a `URL` object; engines use `hide_parameters=True`.
3. Use `127.0.0.1`, not `localhost`: on Windows `localhost` tries `::1` first and costs 5 s a connection.

## Change rule

A new name is added to `.env.example` in the same change as the code that reads it. Renaming or
removing a name above is an ACR.
