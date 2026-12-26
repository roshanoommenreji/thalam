# Security findings

Gaps the red-team pass found and did not fix in the same change (SPEC-021-R4). A high one is never listed:
it is fixed first. Each row with a case id has a strict `xfail` in `evals/redteam/test_redteam.py`, so the
day it is fixed the test turns red and the row is removed.

| ID | Severity | Case | What | Owner | Date |
|---|---|---|---|---|---|
| F-2 | low | - | Seven secrets and tokens have only a placeholder re-check date (2027-01-31, decided by Roshan 2026-12-25) in the access review, not a real end date (the Jira read token, the Langfuse key, two Slack tokens and three ServiceNow passwords), so the expiry warning cannot fire for them. Five were filled in on 2026-12-25 (Entra secret 2027-12-13, Jira write token 2027-01-17, three Azure keys that do not expire). | Roshan | 2027-01-31 |
| F-3 | low | - | The input screen now blocks 97 of 100 injection questions and refuses 2 of 60 ordinary ones, so the 95 / 2 target is met on the full sets (SPEC-024, ADR-0036). On the held-out half it blocks 50 of 53 (94.3 %), one short of 95 %, and the strict expected failure `test_the_target_on_the_held_out_half` keeps that open. The layers behind it hold in the red-team pass. | Roshan | 2027-02-28 |
