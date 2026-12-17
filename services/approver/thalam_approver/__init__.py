"""The approver: carries a yes or no from Slack to the database (SPEC-008, CLAUDE.md rule 3).

It posts a card for each open proposal, nags on a clock, turns an allowed person's click into a
decision through the same code `make decide` uses, and says what happened at the end. It reaches
Slack outbound only (Socket Mode and the Web API) and the database as `thalam_approver`. It holds no
model, no Jira or ServiceNow credential and no executor code, and a test fails if that changes.
"""
