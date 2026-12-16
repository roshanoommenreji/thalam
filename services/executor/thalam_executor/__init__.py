"""The executor: the only process that writes to Jira and ServiceNow (SPEC-007, CLAUDE.md rule 3).

It acts only on a proposal that passed policy, was approved by a person and is still fresh. It
starts in dry-run, asks the policy again before every step, and records each step it takes. The
agent and the gateway never import this package, and a test fails if they name its settings.
"""
