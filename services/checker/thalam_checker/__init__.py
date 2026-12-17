"""The readiness gate: twelve checks as code, one stored run per release (SPEC-009).

It reads the graph, Jira, ServiceNow and the evidence, answers each check pass, fail or unknown, and
writes a run and its results as `thalam_checker`. It holds no write key to Jira or ServiceNow, no
model and no Slack token. A source it cannot read is `unknown`, never `pass`.
"""
