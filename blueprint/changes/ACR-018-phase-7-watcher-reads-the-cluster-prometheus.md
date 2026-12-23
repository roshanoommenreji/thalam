# ACR-018: the watcher may read Prometheus by its cluster Service name (SPEC-013-R9)

| Field | Value |
|---|---|
| Kind | minor; one accepted host added to an existing check, none removed |
| Version | ARCH-2.14 → ARCH-2.15 |
| Affects | K3, `blueprint/BASELINE.lock` |
| Impact | `PROMETHEUS_URL` now also accepts `http://prometheus:<port>`. No new setting, table, role, grant, port or Azure resource |
| Status | approved (Roshan said to start the fix on 2026-12-23) |

## Why

Lab 12 was run on a real VM for the first time on 2026-12-23. The watch job is a pod and reaches
Prometheus by the Service the chart creates, `prometheus`. The watcher accepted only `127.0.0.1` and
`localhost`, so it refused the job's own address and the watch could not run. The tests used a fake
Prometheus on loopback and never joined the job's setting to the watcher's check.

## Change

1. **K3:** `PROMETHEUS_URL` accepts `http` on loopback or on the host name `prometheus`.
2. **Code:** `LOCAL` in `signals.py` gains that one name. Scheme must still be `http`; the host must
   equal `prometheus` exactly (not a suffix, not a prefix, no user info).
3. **Test:** an ops test hands the job's own `PROMETHEUS_URL` to the watcher's check.

## What does not change

Rule 3: the watcher stays read-only and GET-only, with fixed query templates and a validated component
name. Rule 4: nothing from Prometheus is kept as text. The check still exists to stop the setting
pointing at an outside address; it now names exactly one in-cluster host more.

## Rollback

Remove `"prometheus"` from `LOCAL`. The VM's watch job then fails as it did on 2026-12-23.
