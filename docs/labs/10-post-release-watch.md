# Lab 10: watch a release after it ships

> **Status 2026-12-18:** the code and tests are done; the live run below has **not** been done yet.

What you will see: a release is deployed to a fake service, code compares its health before and
after, a person approves in Slack, and the records are closed in the Jira and ServiceNow sandboxes.
Cost: ₹0. Design: [SPEC-011](../specs/SPEC-011-phase-6-post-release-watch.md),
[ADR-0024](../adr/0024-phase-6-post-release-watch.md).

## Before you start

- Labs 01, 05, 06 and 07 done (database, sandboxes and Jira and ServiceNow bots, Slack approval).
- In `.env`: `THALAM_WATCHER_PASSWORD` (any long random value) and `WATCH_WINDOW_MINUTES=2` for this
  lab. The normal value is 15.

```
make sync
make db-up
make migrate      # revision 0009
make db-roles     # eight roles
make load         # payments-gw 3.3.0 and pricing-svc 1.8.0 are change_approved
```

Each release needs its records in the sandboxes: a Jira version named `payments-gw 3.3.0` (and
`pricing-svc 1.8.0`) and a ServiceNow change with correlation id `payments-gw@3.3.0` (and
`pricing-svc@1.8.0`). If they do not exist, create them the
Lab 06 way (file the release proposal in chat, approve it, run the executor).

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
   The bot cannot, on purpose.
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

Stop `make fake-service`, wait a window, and watch again (deploy another release, or reuse one still
`verifying`): the verdict is `unknown`, the exit code is 4 and no proposal is filed.

## When it goes wrong

| You see | Why | Do |
|---|---|---|
| `servicenow.close_change failed (rejected)` | the change has not been advanced | move it to Implement or Review; the executor retries |
| `refused by policy ...: watch_stale` | the watch was over an hour old when filed | watch again |
| `unknown` | Prometheus is down or has too little history | `make watch-up`, wait a window |

## Stop

Ctrl+C the watcher, approver and executor terminals, then
`docker compose --profile watch stop prometheus`.
