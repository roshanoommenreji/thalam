# Lab 12: the whole loop on the VM

> **Status 2026-12-19: not yet run.** The code and tests exist; no step below has run on a real VM.
> Expected results are what the tests and the code say should happen.

What you will see: a release is checked, proposed, approved in Slack, acted on and watched, with no
Thalam process running on your laptop. Cost: the VM of Lab 11, about ₹14 an hour. No new Azure
resource and no hosted model call. Design: [SPEC-013](../specs/SPEC-013-phase-7-full-loop-on-the-vm.md),
[ADR-0026](../adr/0026-phase-7-write-tokens-on-the-session-vm.md).

## Before you start

- Lab 11 done once. Labs 06, 07 and 10 done (sandbox bots, the Slack app, the watch).
- In `.env`, besides Lab 11's: the Slack settings (`SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`,
  `SLACK_CHANNEL_ID`, `SLACK_APPROVERS`) and the settings listed in
  `infra/modules/staging-vm/secrets.json`. The five write settings in `write-secrets.json` are only
  needed for the live part.
- `deploy/apps/staging/release.yaml` on `main` names an image built after SPEC-013 merged
  ([Lab 14](14-flux-and-promotion.md)).
- **The laptop's approver is off.** Both would share one Slack app, and a click could reach either.
- `make vault-push` run again: it now sends the Slack tokens and the ServiceNow read password.

**Who can approve.** On the VM, four-eyes is always on: whoever files a proposal cannot approve it.
`SLACK_APPROVERS` must name your Entra object id (`<Slack ID>=<OS login>+<object id>`), or the
approver cannot tell that you filed a web chat proposal, and four-eyes silently does not apply.
Working alone, you therefore need a second identity to file: a test user in Entra, listed in
`WEB_ALLOWED_USERS`, is the simplest.

## Start

```
make staging-up
```

Open the tunnel it prints, as in Lab 11. Then on the VM, `sudo k3s kubectl get pods` should show
`approver`, `executor`, `prometheus` and `fake-service` running beside slice 1's pods.

## Check, propose, approve (dry run)

```
make staging-run JOB=check COMPONENT=payments-gw VERSION=3.3.0
```

In the web chat, signed in as the filer:

```
File a release proposal for ledger-svc 4.3.0.
```

Expected: a Slack card within seconds.

1. **Negative case first.** The filer clicks Approve: refused, four-eyes, and no decision written.
2. You (a different identity) click **Approve**. The executor's log
   (`sudo k3s kubectl logs deploy/executor`) shows `would do jira.create_version` and
   `would do servicenow.create_change`. Nothing appears in either sandbox. A dry run records no
   outcome, so the chat stays paused.
3. File a second release and click **Deny**: outcome `denied`, and that chat resumes.

## Watch, both ways

```
make staging-run JOB=deploy COMPONENT=payments-gw VERSION=3.3.0
make staging-run JOB=watch COMPONENT=payments-gw VERSION=3.3.0 WINDOW=2
```

The change in ServiceNow must be in **Implement** or **Review** first (Lab 10, step 1). Expected:
`healthy`. Then:

```
make staging-run JOB=deploy COMPONENT=pricing-svc VERSION=1.8.0
make staging-degrade COMPONENT=pricing-svc
make staging-run JOB=watch COMPONENT=pricing-svc VERSION=1.8.0 WINDOW=2
make staging-recover
```

Expected: `degraded`, and the command exits 1. Wait at least two minutes after `staging-up`, or
Prometheus has too little history and the verdict is `unknown`.

Release notes run the same way: `make staging-run JOB=notes COMPONENT=.. VERSION=..`.

## Live, once (needs Roshan's go)

Check first that neither sandbox already holds records for the release you pick.

```
make staging-live     # write settings to the vault and the VM; executor restarts live
```

File the proposal, approve it from the other identity. Expected: one Jira version and one ServiceNow
change with correlation id `ledger-svc@4.3.0`. To show there is no duplicate (R7), approve the same
release again on a rebuilt database (the next session's VM): the executor should report
`already_done`. Then, at once:

```
make staging-dry      # executor back to dry-run; write settings gone from the VM and the vault
```

`staging-dry` is safe to repeat, and still empties the vault if the VM is already gone. A
`staging-live` that fails part way runs it itself.

## Before you delete

```
make staging-records  # proposals, decisions, executions, outcomes, audit events → ~/thalam-records
make staging-down
make azure-sweep      # must end CLEAN; fails if a write setting is still in the vault
```

The records hold Slack user IDs: they are written outside the repository, and the command refuses a
path inside it.

## Measured

Not yet run.

| What | Value |
|---|---|
| Memory in use with every pod up (`free -h` on the VM) | |
| Click to the executor's `would do` step (dry run) | |
| Click to the outcome (live) | |
| `staging-up` and first boot, with the four new pods | |

## When it goes wrong

| What you see | Why, and what to do |
|---|---|
| A click does nothing | The laptop's approver is running and took it. Stop it |
| The filer's own click is accepted | `SLACK_APPROVERS` lacks the filer's object id. Fix, `vault-push`, rebuild the VM |
| `unknown` from a watch | Prometheus has less than one window of history. Wait and watch again |
| `FAIL could not read the VM's image` | No VM, or the gateway is not deployed yet |
| The sweep fails on "no write setting is stored" | A live session was not closed: `make staging-dry` |
