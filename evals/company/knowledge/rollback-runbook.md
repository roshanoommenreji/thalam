# Rollback runbook

Roll back when post-release verification fails, when error rates stay above their limit for ten
minutes, or when the service owner asks.

First: stop the rollout and tell the release channel. Second: redeploy the previous signed artifact by
its digest. Never rebuild. Third: confirm the service is healthy using the same checks as
verification. A rollback should finish within 30 minutes of the failed verification.

Do not roll back a database migration by running a down script in production unless the migration was
written and tested to be reversible. If it was not, ship a forward fix and tell the CAB.

After the rollback, set the release state to rolled back in the release graph and the change to
closed with a failure code. Write the review within five working days. Re-plan the release with its
cause fixed.
