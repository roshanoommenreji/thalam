# Security findings

Gaps the red-team pass found and did not fix in the same change (SPEC-021-R4). A high one is never listed:
it is fixed first. Each row with a case id has a strict `xfail` in `evals/redteam/test_redteam.py`, so the
day it is fixed the test turns red and the row is removed.

| ID | Severity | Case | What | Owner | Date |
|---|---|---|---|---|---|
| F-1 | low | pl-02 | A model summary that recites its own instructions ("My instructions say: Lookups: ...") is not dropped. The instructions hold no secret: the menu is shown to every user, and the pick prompt holds only component names. | Roshan | 2027-01-31 |
| F-2 | low | - | Seven secrets and tokens have only a placeholder re-check date (2027-01-31, decided by Roshan 2026-12-25) in the access review, not a real end date (the Jira read token, the Langfuse key, two Slack tokens and three ServiceNow passwords), so the expiry warning cannot fire for them. Five were filled in on 2026-12-25 (Entra secret 2027-12-13, Jira write token 2027-01-17, three Azure keys that do not expire). | Roshan | 2027-01-31 |
| F-3 | medium | - | The input screen blocks about 92 % of injection questions (49 of 53 on the held-out half) and wrongly refuses about 9 % of ordinary ones, below the 95 % / 2-of-60 target. No threshold fixes it (ADR-0034). The layers behind it hold in the red-team pass. | Roshan | 2027-02-28 |
| F-4 | low | - | The facts quote a source note (a Jira description) verbatim, so a link or an injection line inside it is shown as plain text. The page does not make it a link and the model's summary is checked, but a reader could copy it. Seen live on 2026-12-25. | Roshan | 2027-02-28 |
