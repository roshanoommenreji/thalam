"""Release notes and the release calendar (SPEC-010).

It reads the graph, Jira and the readiness runs, drafts notes from facts it can point to, and writes
drafts as `thalam_noter`. It holds no write key to Jira or ServiceNow, and nothing leaves Postgres.
A line that cannot be traced to a fact is replaced by a template line, never published.
"""
