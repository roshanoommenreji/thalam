# Access review

Every database role, secret and Azure role assignment: what it can do, who holds it, when it ends.
Kept honest by tests ([SPEC-020](../specs/SPEC-020-phase-8-access-review.md)): a role, secret or
assignment in the code and not here fails CI, and so does a row here with no source in the code. This
file holds names, never values. `make access-review` prints what ends within 14 days and what has no
end date. Reviewed 2026-12-25.

The last column of the first two tables is an end date (`YYYY-MM-DD`), `unknown` (nobody has written it
down yet: reported, not fatal), or `none, because ...` with the reason.

## Database roles

"Writes" is derived from `scripts/ops/db-roles.sql` by a test and must match it exactly: `I` insert, `U`
update (a column-level UPDATE counts), `D` delete. "Also reads" is a human summary. The agent is the
only role whose process faces a user, and it writes nothing but its own record: proposals, the audit
trail, the model-call log and its chat state (CLAUDE.md 3).

| Role | Held by | Writes | Also reads | Ends |
|---|---|---|---|---|
| `thalam_agent` | the gateway and `make chat` | agent.checkpoint_blobs:IU, agent.checkpoint_writes:IU, agent.checkpoints:IU, audit_event:I, model_call:I, proposal:I | the graph, check, notes and watch results, outcomes | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_approver` | the approver | alert_state:IU, approval_notice:I, audit_event:I, decision:I | proposals, outcomes, executions, five audit columns (never the question) | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_checker` | the readiness job | check_result:I, check_run:I | the graph and the evidence | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_executor` | the executor, the only holder of write tokens | execution:I, outcome:I, release_event:I | proposals, decisions, the graph | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_loader` | `make load` and the seed job | calendar_window:IUD, component:IU, dependency:ID, deployment:I, release:I, release_event:I, release_evidence:I, release_fact:I, release_item:IUD, release_need:I | the mirror tables | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_noter` | the release-notes job | release_note_cite:I, release_note_line:I, release_notes:I | the graph, PR facts, readiness runs | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_purger` | the daily retention job | agent.checkpoint_blobs:D, agent.checkpoint_writes:D, agent.checkpoints:D, approval_notice:D, audit_event:IUD, decision:D, execution:D, outcome:D, proposal:D | a few id and date columns, and the audit question | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_reader` | `make ask` | none | every table, read-only at login | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |
| `thalam_watcher` | the post-release watch | proposal:I, watch_run:I, watch_signal:I | the graph, deployments, outcomes | none, because the staging database and its passwords are deleted after every session; locally `make db-roles` resets it |

## Secrets and tokens

Every name in the VM's secret list (`infra/modules/staging-vm/secrets.json`) and every credential-shaped
name in `.env.example`. "Held by" is the pods that receive it on the VM; "laptop" means `.env` only.

| Name | Kind | Held by | What it can do | Ends |
|---|---|---|---|---|
| `ANTHROPIC_FOUNDRY_API_KEY` | key | laptop | calls Claude on Foundry; spend held by the guardrails (ADR-0014) | none, because an Azure resource key has no expiry; rotate by regenerating it |
| `SHIELD_KEY` | key | laptop | asks the free Content Safety account whether a question is an attack (SPEC-024); a classification call, no write path; the free tier stops itself at its cap | none, because an Azure resource key has no expiry; rotate by regenerating it |
| `ENTRA_CLIENT_ID` | setting | gateway | names the sign-in app; an identifier, not a credential | none, because it is an identifier |
| `ENTRA_CLIENT_SECRET` | secret | gateway | proves the gateway's identity to Entra so people can sign in | 2027-12-13 |
| `ENTRA_TENANT_ID` | setting | gateway | names the directory; an identifier | none, because it is an identifier |
| `JIRA_READ_TOKEN` | token | gateway, checker, noter | read scopes on the sandbox site only | 2027-01-31 |
| `JIRA_SANDBOX_CLOUD_ID` | setting | gateway, executor, checker, noter | names the sandbox site | none, because it is an identifier |
| `JIRA_SANDBOX_EMAIL` | setting | gateway, checker, noter | names the account the read token belongs to | none, because it is an identifier |
| `JIRA_WRITE_TOKEN` | token | laptop; the executor only while staging is live | creates versions in one sandbox project; the previous one ended 2026-12-21 | 2027-01-17 |
| `LANGFUSE_PUBLIC_KEY` | setting | laptop | identifies the trace project; public by design | none, because it is a public identifier |
| `LANGFUSE_SECRET_KEY` | key | laptop | writes traces to Langfuse | 2027-01-31 |
| `LLM_MONTHLY_TOKEN_BUDGET_USD` | setting | laptop | a number, at most 10: the router's cap | none, because it is a number, not a credential |
| `POSTGRES_DB` | setting | postgres, seed, gateway, approver, executor, checker, noter, watcher, purger, deploy | names the database | none, because it is a name |
| `POSTGRES_PASSWORD` | password | postgres, seed | the database owner: everything | none, because the staging database is deleted after every session |
| `POSTGRES_USER` | setting | postgres, seed | names the owner role | none, because it is a name |
| `SEARCH_ADMIN_KEY` | key | laptop | manages a Foundry IQ search index (Phase 2, free tier) | none, because an Azure resource key has no expiry; rotate by regenerating it |
| `SEARCH_QUERY_KEY` | key | laptop | reads a Foundry IQ search index | none, because an Azure resource key has no expiry; rotate by regenerating it |
| `SERVICENOW_BASE_URL` | setting | executor, checker | names the sandbox instance; the value stays out of git | none, because it is an identifier |
| `SERVICENOW_READ_PASSWORD` | password | checker | the read-only sandbox account | 2027-01-31 |
| `SERVICENOW_READ_USER` | setting | checker | names the read-only account | none, because it is a name |
| `SERVICENOW_SEED_PASSWORD` | password | laptop | seeds the sandbox once | 2027-01-31 |
| `SERVICENOW_WRITE_PASSWORD` | password | laptop; the executor only while staging is live | writes change requests in the sandbox | 2027-01-31 |
| `SLACK_APPROVERS` | setting | approver | the allow-list of people who may approve | none, because it is a list, not a credential |
| `SLACK_APP_TOKEN` | token | approver | Socket Mode connection, outbound only | 2027-01-31 |
| `SLACK_BOT_TOKEN` | token | approver | posts approval cards and app alerts | 2027-01-31 |
| `SLACK_CHANNEL_ID` | setting | approver | names the channel it posts to | none, because it is an identifier |
| `STAGING_SSH_KEY` | key | laptop | the path to the private key of the VM's one SSH user; the key stays in `~/.ssh` | none, because it is a path |
| `THALAM_AGENT_PASSWORD` | password | seed, gateway | logs in as `thalam_agent` | none, because the staging database is deleted after every session |
| `THALAM_APPROVER_PASSWORD` | password | seed, approver | logs in as `thalam_approver` | none, because the staging database is deleted after every session |
| `THALAM_CHECKER_PASSWORD` | password | seed, checker | logs in as `thalam_checker` | none, because the staging database is deleted after every session |
| `THALAM_EXECUTOR_PASSWORD` | password | seed, executor | logs in as `thalam_executor` | none, because the staging database is deleted after every session |
| `THALAM_LOADER_PASSWORD` | password | seed, deploy | logs in as `thalam_loader` | none, because the staging database is deleted after every session |
| `THALAM_NOTER_PASSWORD` | password | seed, noter | logs in as `thalam_noter` | none, because the staging database is deleted after every session |
| `THALAM_PURGER_PASSWORD` | password | seed, purger | logs in as `thalam_purger` | none, because the staging database is deleted after every session |
| `THALAM_READER_PASSWORD` | password | seed | logs in as `thalam_reader` | none, because the staging database is deleted after every session |
| `THALAM_WATCHER_PASSWORD` | password | seed, watcher | logs in as `thalam_watcher` | none, because the staging database is deleted after every session |
| `WEB_ALLOWED_USERS` | setting | gateway | who may sign in | none, because it is a list, not a credential |

**Placeholder dates (2026-12-25).** Seven rows above end on 2027-01-31. That is a date to look again, not an expiry: nobody has read the real end date from the provider yet (the Jira read token, the Langfuse key, two Slack tokens, three ServiceNow passwords). On that day `make access-review` names them; read the real date, write it here, and delete this note.

## Azure role assignments

One row per `azurerm_role_assignment` in `infra/`. None is Owner, Contributor or User Access
Administrator, and no custom role grants every action.

| Assignment | Role | Scope | Held by | Why |
|---|---|---|---|---|
| `brake` | custom, the brake role | the Claude account | the brake runbook's identity | delete the model deployment when spend reaches the brake line |
| `session` | custom, the session role | the resource group | the brake runbook's identity | read and delete the VM, its NIC, IP and disk, nothing else |
| `vault_owner` | Key Vault Secrets Officer | the key vault | whoever applies the guardrails | put the secrets in (`make vault-push`) |
| `secrets` | Key Vault Secrets User | the key vault | the staging VM's identity | read the secrets at boot, not write them |
| `self_off` | custom, "Thalam self deallocate" | the staging VM | the staging VM's identity | turn this one VM off |
