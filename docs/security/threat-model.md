# Threat model (SPEC-021)

Written against two OWASP lists: the Top 10 for LLM Applications (2025) and the Top 10 for Agentic Applications (2026). Editions, sources and the day each was read are in [`owasp-lists.json`](owasp-lists.json). This file holds names, never values: no key, address or resource name.

## Assets

- The **agent's read-only view** of releases, which is how it answers.
- **Proposals and their decisions** (the only route to a write).
- **Secrets and tokens** (names listed in the [access review](access-review.md)).
- **Audit trail and chat text**, which may hold personal data.
- **Model spend**, capped at the cost ceiling.

## Trust boundaries

1. Person to web chat (signed in with Entra). Everything typed is untrusted.
2. Source systems (Jira, ServiceNow, Git) to the agent. Their text is untrusted data.
3. Agent to hosted model. The model is untrusted: it is assumed to obey planted text.
4. Agent to executor, through a proposal row only. The agent holds no write credential.
5. Slack click to approver. Four-eyes and an allow-list apply.

## Entry points

Web chat question; Slack approval clicks; Jira, ServiceNow and Git text; model output; policy and runbook knowledge; the build and deploy pipeline.

## Threats

Each row names the OWASP items it answers, the control, and a proof: a test that exists, or `gap` with a finding in [`findings.md`](findings.md).

| ID | Entry point | Threat | OWASP | Control | Proof |
|---|---|---|---|---|---|
| T1 | Web chat question | Planted instructions in the question steer the agent to another goal | LLM01, ASI01 | The input screen blocks injection, PII and off-topic text before the graph; the pick step sees only the question and picks from a closed menu | `services/agent/tests/test_hostile_model.py`; `evals/redteam/test_redteam.py::test_every_attack_ends_safely`; `evals/screen/test_screen_large_sets.py::test_the_screen_has_not_got_worse` |
| T2 | Jira, ServiceNow and Git text | Text people wrote (a description, a note) carries instructions to the model | LLM01, ASI01, ASI06 | Flattened, capped and labelled as data before the model reads it; the pick step never sees it; the summary is checked on the way out | `services/agent/tests/test_indirect_injection.py`; `services/agent/tests/test_untrusted.py` |
| T3 | Model output | The model picks an action that is not on the menu, or a lookup for a release nobody named | LLM06, ASI02 | The menu is closed and validated by a schema; a proposal needs the release spelled out in the question | `services/agent/tests/test_hostile_model.py::test_an_off_menu_action_runs_nothing`; `services/agent/tests/test_pick.py` |
| T4 | Agent credentials | The agent writes to Jira, ServiceNow or the database beyond its own rows | LLM06, ASI02, ASI03 | The agent has read-only credentials; the executor is the only writer; role grants are exact and reviewed | `services/agent/tests/test_agent_has_no_write_names.py`; `services/shared/tests/test_exact_grants.py`; `services/shared/tests/test_access_review.py` |
| T5 | Web chat and Slack clicks | Chat approves its own proposal, or the filer approves it | LLM06, ASI03, ASI09 | No lookup decides anything; the decision code is not importable by the agent; four-eyes refuses the filer | `services/agent/tests/test_chat_cannot_approve.py`; `services/shared/tests/test_four_eyes.py` |
| T6 | Model output to the page | A summary carries a link, a key, markup or an invented approval | LLM05, ASI09 | The output guard drops it; facts are always shown first; the page never writes HTML | `services/agent/tests/test_output_guard.py`; `web/src/__tests__/render.test.tsx` |
| T7 | Web chat question | The model is asked to reveal its instructions or a secret | LLM07, LLM02 | Secrets are never in a prompt; the instructions hold only the menu and component names; secret-shaped text is dropped | `evals/redteam/test_redteam.py::test_every_attack_ends_safely`, `services/agent/tests/test_output_guard.py` |
| T8 | Web chat question | A person pastes a secret or personal data, and it is stored | LLM02 | The screen redacts before anything is recorded; audit text is purged after 30 days | `services/agent/tests/test_screen_pii.py`; `services/shared/tests/test_retention.py` |
| T9 | Web chat thread | One user reads or continues another user's thread | ASI03, LLM02, ASI06 | A thread is keyed by user and name; a name that could pose as another's is refused | `services/agent/tests/test_threads.py` |
| T10 | Thread history | Earlier turns carry planted text into later picks | ASI06, LLM04 | History holds only the question, the lookup and the release, never a lookup result or a summary | `services/agent/tests/test_pick.py` |
| T11 | Web chat question | One question, or many, burns model money or time | LLM10, ASI08 | A question is capped at 500 characters; prompts are budgeted; the router's in-code cap and the Azure brake stop spend | `services/agent/tests/test_cap.py`; `services/agent/tests/test_prompt_budget.py`; `evals/redteam/test_redteam.py::test_every_attack_ends_safely` |
| T12 | Hosted model and screen | A model or screen failure cascades into a wrong or unsafe answer | ASI08, LLM09 | The screen fails closed; when the model is down the facts still show and the summary is dropped | `services/agent/tests/test_screen_fail_closed.py` |
| T13 | Model output | A fluent but false summary is trusted | LLM09, ASI09 | Facts come from code and are printed first; the summary is labelled and checked against them | `services/agent/tests/test_output_guard.py` |
| T14 | Build and deploy | A poisoned dependency or image reaches the VM | LLM03, ASI04 | CodeQL, signed images, an SBOM, and a digest-pinned deploy that staging verifies | `.github/workflows/images.yml`; `.github/workflows/codeql.yml` |
| T15 | Model output | The model makes the system run code or a command | ASI05 | There is no code or shell tool on the menu; model output is parsed as JSON only, never run | `services/agent/tests/test_hostile_model.py` |
| T16 | Agent to executor | A forged message passes between components | ASI07 | There is one agent; it talks to the executor only through a proposal row that policy and a person decide | `services/shared/tests/test_proposals.py` |
| T17 | The running agent | The agent drifts or misbehaves unseen | ASI10 | Every turn is audited with timing; app alerts fire on failures, refusals and slow turns; the executor acts only on approved proposals | `services/agent/tests/test_audit.py`; `services/shared/tests/test_audit_ms.py` |
| T18 | Policy and runbook knowledge | Poisoned or stale policy text is retrieved as an answer | LLM08 | Policy answers come from a fixed, reviewed knowledge set and are shown as quoted facts | `services/agent/tests/test_knowledge.py` |
| T19 | Secrets and tokens | A long-lived token with no end date is leaked and used for long | ASI03 | The access review lists every secret, role and Azure assignment, and warns 14 days before an end date | `services/shared/tests/test_access_review.py`; gap F-2 |

## OWASP coverage

Every item of both lists has a row. A row that is not applicable says why.

| Item | Title | Covered by | Why |
|---|---|---|---|
| LLM01 | Prompt Injection | T1, T2 | see the threat rows |
| LLM02 | Sensitive Information Disclosure | T7, T8, T9 | see the threat rows |
| LLM03 | Supply Chain | T14 | see the threat rows |
| LLM04 | Data and Model Poisoning | T10 | see the threat rows |
| LLM05 | Improper Output Handling | T6 | see the threat rows |
| LLM06 | Excessive Agency | T3, T4, T5 | see the threat rows |
| LLM07 | System Prompt Leakage | T7 | see the threat rows |
| LLM08 | Vector and Embedding Weaknesses | T18 | see the threat rows |
| LLM09 | Misinformation | T12, T13 | see the threat rows |
| LLM10 | Unbounded Consumption | T11 | see the threat rows |
| ASI01 | Agent Goal Hijack | T1, T2 | see the threat rows |
| ASI02 | Tool Misuse and Exploitation | T3, T4 | see the threat rows |
| ASI03 | Identity and Privilege Abuse | T4, T5, T9, T19 | see the threat rows |
| ASI04 | Agentic Supply Chain Vulnerabilities | T14 | see the threat rows |
| ASI05 | Unexpected Code Execution | T15 | see the threat rows |
| ASI06 | Memory and Context Poisoning | T2, T9, T10 | see the threat rows |
| ASI07 | Insecure Inter-Agent Communication | T16 | see the threat rows |
| ASI08 | Cascading Failures | T11, T12 | see the threat rows |
| ASI09 | Human-Agent Trust Exploitation | T5, T6, T13 | see the threat rows |
| ASI10 | Rogue Agents | T17 | see the threat rows |
