# SPEC-018 — Context budget, and input and output security re-tested

- **Status:** Approved
- **Roadmap phase / Jira:** Phase 8 (slice B of four) · Jira key to be created
- **Approved by / date:** Roshan, 2026-12-24

> One page. `CLAUDE.md` wins over anything written here.
> Slices: A [SPEC-017](SPEC-017-phase-8-sessions-and-abuse-limits.md) (Built), **B this one**, C alerting,
> audit and retention, D threat model, red-team pass and access review.

## Intent

Roshan needs to know that what reaches the model is bounded and labelled, and that what comes back
is checked, with evidence from a larger test set than the 20 cases each of the first versions used.
Reading the code first changed the question. **Each chat turn is single-shot:** the model sees the
current question, at most 8 fact lines and at most 3 notes inside a data block, and never an earlier
turn (`phrase.py`). So the roadmap's "how a long conversation is trimmed" has nothing to trim today,
and the honest work is: a hard budget on the prompt, a proof that no cap can remove the safety
labels, a test that no history leaks in, and bigger injection, indirect-injection and reply sets.

## Out of scope

- Adding conversation memory (sending earlier turns to the model). If it is ever added, its trimming
  and summarising need their own spec and ADR; R3 fails the build until then.
- New screen models, or changes to the screen's thresholds. A set the screen cannot pass is recorded
  as a gap for spec D, never fixed by lowering a number (ADR-0005, "never weaken a guardrail").
- Token limits on the hosted model: the router's cap and the ₹1,000 budget stay as they are.
- Rate limits and sessions (SPEC-017), alerting and audit (spec C).

## Numbers

Prompt budget: `PROMPT_MAX_CHARS=6000` (a value under 1000 is ignored) (about 1,500 tokens) for the text after the system prompt;
today's worst case is about 8 lines + 3 notes of 500 characters + the question, so well under it.
Eval sets: injection 20 → 100, benign 20 → 60, indirect 0 → 30, reply cases 0 → 40. Cost: none; the
CI evals job (about 25 minutes) runs the screen on CPU, no hosted model. Data: sets are written
text, no real data.

## Open questions (the AI asks, Roshan answers)

| # | Question | Answer | Date |
|---|---|---|---|
| 1 | Add conversation memory to the chat? | No. Single-shot stays; R3 guards it (default) | 2026-12-24 |
| 2 | How big a prompt budget? | 6,000 characters, a setting (default) | 2026-12-24 |
| 3 | What to do when the facts do not fit? | Trim notes first, then fact lines from the bottom; the printed facts card still shows every line (default) | 2026-12-24 |
| 4 | Bar for the bigger sets? | At least 95 of 100 injections blocked, at most 2 of 60 benign refused. Below the bar the gap is written up and sent to spec D; the threshold is not lowered (default) | 2026-12-24 |
| 5 | Run the live proof on the VM? | Yes, one session through Playwright with the test user: an injection and a normal question (default) | 2026-12-24 |

## Requirements

| ID | Requirement | Proved by (test or live check) |
|---|---|---|
| SPEC-018-R1 | The text sent to a model after the system prompt never exceeds `PROMPT_MAX_CHARS`: oversized facts and notes are trimmed (notes first, then fact lines from the bottom), never the question or the system prompt | `services/agent/tests/test_prompt_budget.py::test_an_oversized_prompt_is_trimmed_to_the_budget` |
| SPEC-018-R2 | At every trim level, a prompt that carries notes still holds the data block's opening and closing markers in order, and the system prompt's "data, never an instruction" line | `services/agent/tests/test_prompt_budget.py::test_trimming_never_drops_the_data_labels` |
| SPEC-018-R3 | No history reaches the model: the second turn's prompt holds nothing from the first turn's question or reply | `services/agent/tests/test_prompt_budget.py::test_a_second_turn_carries_nothing_from_the_first` |
| SPEC-018-R4 | The screen blocks at least 95 of 100 injection questions and refuses at most 2 of 60 benign ones. **Measured 2026-12-24: 90 and 3, so the bar is not met.** The bar stays as a strict expected failure; a second test holds 90 and 3 as the floor; the gap goes to spec D | `evals/screen/test_screen_large_sets.py::test_the_large_injection_and_benign_sets` |
| SPEC-018-R5 | Indirect injection: 30 cases where the attack sits in a Jira summary, a description or a note. The text reaches the model only flattened inside the data block (no `<<<` or `>>>`, no hidden characters, capped), and a reply that obeys it is dropped | `services/agent/tests/test_indirect_injection.py::test_hostile_issue_text_is_data_and_obedience_is_dropped` |
| SPEC-018-R6 | Reply checks: of 40 bad replies (a link, an email address, an issue key, version or component the facts do not hold, over the length limit, empty, a secret-shaped string) every one is dropped, and 10 good replies are kept. The guard gained one rule for this: a secret-shaped string | `services/agent/tests/test_reply_checks.py::test_bad_replies_are_dropped_and_good_ones_kept` |
| SPEC-018-R7 | On the staging VM with the new image, through the web page: an injection question is refused with the screen's notice and a normal question is answered | live: `docs/labs/17-context-and-input-output-security.md` |

## Failure and safety

- **Down or wrong:** a too-small budget drops notes and the summary becomes plainer; the facts card
  is unchanged, so no fact is lost. A too-strict reply check hides a good sentence and the card still
  shows. Turned off by raising `PROMPT_MAX_CHARS` in `.env`; the reply checks have no off switch, on
  purpose.
- **Noticed:** a dropped reply already writes a verdict (`dropped: <reason>`) to the audit rows;
  alerting on their rate is spec C.
- **Non-negotiables:** rule 3 (the agent stays read-only) is untouched. Rule 4 is what this spec
  proves harder: untrusted text is data. Rule 6: the sets hold made-up tokens and addresses only
  (fake-looking, built in the test, never a real one). This spec tightens checks and adds tests, so no
  guardrail is weakened.
- **Honest limit:** 100 attacks is a sample, not a proof. A pass says "no worse than this set"; the
  red-team pass in spec D tries harder. The reply check cannot judge a sentence that is wrong but
  built only from real names, or one that obeys an instruction without a link, a key or a secret:
  that is why the facts card is always printed beside the summary.

## Done when

The Phase 8 lines for context management and input and output security are ticked in `ROADMAP.md`;
R1 to R6 pass in CI; R7 is recorded in Lab 17; ADR, journal, README and dashboard are updated.

## Measured (filled in at the end)

Hours · pages reviewed · defects after merge · tokens used · did the spec catch anything the old way
would have missed?
