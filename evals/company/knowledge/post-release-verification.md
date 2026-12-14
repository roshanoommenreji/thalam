# Post-release verification

Verification starts when the deployment finishes and ends when the owner marks the release verified.
It lasts at least 30 minutes for a normal change and at least 15 minutes for a standard change.

The owner checks four things: the service's health checks are green, error rates are no higher than
before the release, latency is within its limit, and the key business flow works end to end. The
checks are listed in the service's runbook.

If any check fails and the cause is not understood within 15 minutes, start the rollback runbook.

When verification passes, the owner marks the release released, closes the change as successful, and
sends the release notes. A change is never closed as successful before verification passes.
