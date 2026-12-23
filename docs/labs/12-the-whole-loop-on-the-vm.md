# Lab 12: the whole loop on the VM

> **Status 2026-12-23: run on a real VM in three sessions; every proof done.** Proved live: the card, the
> four-eyes refusal, an approval that leaves `would do` steps and no outcome, a deny that resumes its
> chat, the records copy (R5, R6, R10, R11), the watch both ways on the image that carries the
> ACR-018 fix (R9), and one live write that made one Jira version and one ServiceNow change (R7).
> And the same release approved again on a rebuilt database: `already_done` twice, no second copy (R7).
> The lab says what happened where it differs from what was expected.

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

**Sign-in for the test user.** The tenant enforces MFA, so a new test user must enrol an
authenticator on first sign-in. "Set up a different authentication app" shows a plain setup key,
which any authenticator, or a few lines of Python, can turn into the six-digit codes.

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
3. File a second release and click **Deny**: outcome `denied`, and that chat resumes. The web chat
   keeps one thread per person, and a dry-run approval leaves it paused, so the web page cannot file
   again. The test posted to `/api/ask` with a second thread name instead, as the page does (with
   its CSRF token); the notice for that thread then read "denied: nothing was created".

## Watch, both ways

```
make staging-run JOB=deploy COMPONENT=payments-gw VERSION=3.3.0
make staging-run JOB=watch COMPONENT=payments-gw VERSION=3.3.0 WINDOW=2
```

The change in ServiceNow must be in **Implement** or **Review** first (Lab 10, step 1). Expected, and seen:
`healthy`, all four signals passing. Then:

```
make staging-run JOB=deploy COMPONENT=pricing-svc VERSION=1.8.0
make staging-degrade COMPONENT=pricing-svc
make staging-run JOB=watch COMPONENT=pricing-svc VERSION=1.8.0 WINDOW=2
make staging-recover
```

Expected, and seen: `degraded` (errors 0.01 to 0.106, latency 0.2 to 0.46, both failing), and the
command exits non-zero, with a rollback proposal filed. Wait at least two minutes after `staging-up`, or
Prometheus has too little history and the verdict is `unknown`.

Release notes run the same way: `make staging-run JOB=notes COMPONENT=.. VERSION=..`.

## Live, once (needs Roshan's go)

Check first that neither sandbox already holds records for the release you pick.

```
make staging-live     # write settings to the vault and the VM; executor restarts live
```

File the proposal, approve it from the other identity. Expected, and seen on 2026-12-23: one Jira version
(`ledger-svc 4.3.0`) and one ServiceNow change with correlation id `ledger-svc@4.3.0`, and the
outcome `done` about 4 s after the click. Both sandboxes were read first (none existed) and again
afterwards (exactly one each). To show there is no duplicate (R7), restore the saved
database onto a new VM (`make staging-restore`), run `staging-live` again, file the same release as
a new proposal and approve it. Seen on 2026-12-23 (third session): the executor reported
`already_done` for both steps, and the sandboxes still held exactly one version (10037) and one
change (CHG0030015). Then, at once:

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

Three sessions on 2026-12-23: dry run, then the watch and one live write, then the restore and the repeat.

| What | Value |
|---|---|
| Memory in use with every pod up (`free -h` on the VM) | 2.7 GiB of 15 |
| Click to the executor's `would do` step (dry run) | about 7 s |
| Click to the `denied` outcome | about 5 s |
| Click to the outcome (live) | about 4 s (Jira version and ServiceNow change both done) |
| `staging-up` and first boot, with the four new pods | all pods running about 6 minutes after the VM was up; the first `staging-verify` failed all ten checks until then |

## What proves which requirement

| Requirement | Proved by | Seen on 2026-12-23 |
|---|---|---|
| SPEC-013-R1 | ADR-0025 amended before any write token reached the vault | `staging-live` pushed only the named write settings; `staging-dry` removed them |
| SPEC-013-R5 | A card for a web-chat proposal; only an allow-listed click decides | the filer's own click was refused (`four-eyes`); the approver's click decided |
| SPEC-013-R6 | Dry-run approval records `would do` steps and no outcome; a deny records `denied` | `would do` about 7 s after the click, no outcome; `denied` about 5 s after |
| SPEC-013-R11 | Memory and click-to-outcome timings recorded | the Measured table above |

## When it goes wrong

| What you see | Why, and what to do |
|---|---|
| A click does nothing | The laptop's approver is running and took it. Stop it |
| The filer's own click is accepted | `SLACK_APPROVERS` lacks the filer's object id. Fix, `vault-push`, rebuild the VM |
| `unknown` from a watch | Prometheus has less than one window of history. Wait and watch again |
| `FAIL could not read the VM's image` | No VM, or the gateway is not deployed yet |
| `PROMETHEUS_URL must be an http address on ...` from `watch` | Fixed by ACR-018 (the job's `prometheus` name was refused). An older image still has it |
| The tunnel dies after a few minutes, or "address already in use" on the VM | `kubectl port-forward` drops; a left-over one holds the port. Run it in a retry loop and `pkill -f 'port-forward deploy/gateway'` first |
| `check` shows UNKNOWN for `scope_done` and `in_window` | Known since the earlier slices, not a VM problem: the seeded releases name issues the sandbox Jira does not hold. The VM's checker has every setting it needs |
| The sweep fails on "no write setting is stored" | A live session was not closed: `make staging-dry` |
