# Lab 10: watch a release after it ships

> **Status 2026-12-18:** run live, all three cases (results in SPEC-011, "Measured"). This run is
> the live proof for SPEC-011-R15.

What you will see: a release is deployed to a fake service, code compares its health before and
after, a person approves in Slack, and the records are closed in the Jira and ServiceNow sandboxes.
Cost: ₹0. Design: [SPEC-011](../specs/SPEC-011-phase-6-post-release-watch.md),
[ADR-0024](../adr/0024-phase-6-post-release-watch.md).

## Before you start

- Labs 01, 05, 06 and 07 done (database, sandboxes and Jira and ServiceNow bots, Slack approval).
- In `.env`: `THALAM_WATCHER_PASSWORD` (any long random value) and `WATCH_WINDOW_MINUTES=2` for this
  lab. The normal value is 15.
- Working alone, add `APPROVAL_FOUR_EYES=off` too. Without it you cannot approve a proposal you
  filed yourself, and the card stays open. It works only when `THALAM_ENV` is `local` or unset.
  Restart the approver after changing it, and remove the line when the lab ends.

```
make sync
make db-up
make migrate      # revision 0009
make db-roles     # eight roles
make load         # payments-gw 3.3.0 and pricing-svc 1.8.0 are change_approved
```

Each release needs its records in the sandboxes: a Jira version named `payments-gw 3.3.0` (and
`pricing-svc 1.8.0`) and a ServiceNow change with correlation id `payments-gw@3.3.0` (and
`pricing-svc@1.8.0`). For a release that has none, start `make approver` and `make executor-watch`,
file a proposal and approve the card:

```
make chat Q="file a proposal to create the release records for pricing-svc 1.8.0"
```

## Start the signals

Two terminals, left running:

```
make fake-service     # metrics on 127.0.0.1:9100
make watch-up         # Prometheus on 127.0.0.1:9090
```

Wait until Prometheus has at least one window (2 minutes) of history. A watch with less is
`unknown`, which is correct: it cannot see.

## A healthy release

1. In ServiceNow, a person moves the change for `payments-gw@3.3.0` to **Implement** or **Review**.
   The bot cannot, on purpose. A new change needs: set an **Assignment group**, **Request
   Approval**, approve on the **Approvers** tab at each stage until it is **Scheduled**, then
   **Implement**.
2. `make deploy COMPONENT=payments-gw VERSION=3.3.0`
3. `make watch COMPONENT=payments-gw VERSION=3.3.0` waits for the window, prints the four numbers,
   says `healthy` and files a proposal.
4. In two more terminals: `make approver` and `make executor-watch` (both write to real sandboxes).
5. Approve the card in Slack.

Expected: the change is **Closed** with code `successful`, the Jira version is **released**, and
`make proposals ALL=1` shows the proposal `done`.

## A degraded release

The same with `pricing-svc` 1.8.0, and after `make deploy` make the service unhealthy:

```
curl -X POST "http://127.0.0.1:9100/degrade?component=pricing-svc"
```

`make watch` says `degraded` and exits 1 (make reports 2). The card says rolling back is for a
person. After approval the change is closed `successful_issues`, a rollback recommendation is
recorded and the release stays `verifying`. Undo with `curl -X POST http://127.0.0.1:9100/recover`.

## The negative case

Stop Prometheus (`docker compose --profile watch stop prometheus`) and watch the degraded release,
which is still `verifying`, again: the verdict is `unknown`, the exit code is 4 (make reports 2) and no
proposal is filed. Stopping `make fake-service` would change nothing here, because the watcher reads
fixed windows around the deployment.

## When it goes wrong

| You see | Why | Do |
|---|---|---|
| `servicenow.close_change failed (rejected)` | the change has not been advanced | move it to Implement or Review; the executor retries |
| `refused by policy ...: watch_stale` | the watch was over an hour old when filed | watch again |
| `unknown` | Prometheus is down or has too little history | `make watch-up`, wait a window |

## Stop

Ctrl+C the watcher, approver and executor terminals, then
`docker compose --profile watch stop prometheus`.
