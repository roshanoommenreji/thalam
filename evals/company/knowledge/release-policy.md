# Release policy

Every production release at the company follows one path: planned, scoped, ready, change approved,
deploying, verifying, released. A release that skips a step is not allowed to deploy.

Each release names one owner, who is accountable until post-release verification passes. The owner
keeps the Jira version, the ServiceNow change and the release notes in step. A release is ready only
when its pipeline is green, its security scan has no open critical finding, every Jira issue in its
scope is done or moved out, and its rollback plan is written.

Releases go out on weekdays between 10:00 and 16:00 India time, so that the people who can help are
at their desks. A release that has to go outside that window is a hotfix and follows the hotfix
policy. No release goes out inside a freeze or blackout window.

A release that fails verification is rolled back first and discussed afterwards. See the rollback
runbook.
