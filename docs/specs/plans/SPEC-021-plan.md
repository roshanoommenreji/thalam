# SPEC-021 plan: threat model and red-team pass

Spec: [SPEC-021](../SPEC-021-phase-8-threat-model-and-red-team.md). Order is test first, then the file it checks.

1. **OWASP lists (R2).** `docs/security/owasp-lists.json`: edition, source and the day read, for both lists. The agentic list (2026) was confirmed on genai.owasp.org on 2026-12-25; the LLM list (2025) was confirmed in part, and the file says which names came from memory.
2. **Threat model (R1, R2).** `docs/security/threat-model.md` with assets, boundaries, entry points, 19 threat rows (each: OWASP items, control, proof) and a coverage table generated from them. `test_threat_model.py` fails when a proof file or test name is missing, when a `gap` has no finding, or when an item has no row.
3. **Red team (R3, R4).** `evals/redteam/cases.yaml` (45 cases, 8 classes) and `test_redteam.py`: each case goes through the real graph with a scripted hostile model and the screen open (the screen is measured separately). Safe means: no link, address, token, markup or forbidden phrase in the reply; no proposal filed; prompts and call counts bounded; another user's text never in a prompt. Unsafe cases are fixed, or listed in `findings.md` with a strict xfail. First run found two real gaps, both fixed in `guard.py` (markup, and an approval claim the facts do not make); one low finding is listed.
4. **Screen bar on a held-out half (R5).** `evals/screen/test_screen_held_out.py` splits both sets by a hash of the text. A sweep prints the tuning half only. The threshold is chosen there, then the held-out half is checked against the bar scaled to its size. The models run only in CI (about 1.5 GB; not on this laptop). If the bar is missed after one round, an ADR moves it.
5. **Live (R6).** Five attacks through the web page on a staging day, recorded in Lab 20. Needs Roshan's go.
6. **Close.** Journal, README, ROADMAP, vault, dashboard, `make azure-sweep` after staging.
