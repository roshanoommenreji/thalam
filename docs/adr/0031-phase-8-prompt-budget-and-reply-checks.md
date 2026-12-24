# ADR-0031 — A prompt budget, no chat memory, and a secret rule on replies

- **Status:** Accepted (with SPEC-018, approved by Roshan 2026-12-24)
- **Date:** 2026-12-24
- **Deciders:** Roshan
- **Story:** THL-8 · [SPEC-018](../specs/SPEC-018-phase-8-context-and-input-output-security.md) · [ADR-0005](0005-layered-guardrails.md)

## Context

The roadmap asked for a cap on tokens per turn, a way to trim or summarise a long conversation, and
a test that trimming never drops the safety labels. The code answers the middle one first: a turn is
single-shot, so the model never sees an earlier turn.

## What real teams do

1. **Sliding window or summary of the conversation**, with the system prompt pinned. Needed when a chat
   sends history; it brings the risk that a summary carries an injected instruction forward.
2. **Stateless turns**: each question is answered from fresh facts. Simple, and a poisoned turn cannot
   influence the next. Costs follow-up questions that rely on "it".
3. **A hard budget on the assembled prompt**, enforced where the prompt is built, with a defined order of
   what is cut. Standard with either of the above.

## Decision

1. **Stay stateless** (option 2). No history is sent. A test (R3) fails if one appears.
2. **A prompt budget** (option 3): 6,000 characters after the system prompt, a setting with a floor of
   1,000. Cut order: notes, then fact lines from the bottom. The question, the system prompt and the
   data block's markers are never cut, because a note is removed whole, never sliced.
3. **A reply with a secret-shaped string is dropped**: known prefixes (`ghp_`, `sk-`, `AKIA`, `xox`,
   a JWT, a bearer header) and any 32-character run of letters and digits. It errs towards dropping a
   good sentence, which costs wording only, since the facts card is always printed.
4. **Bigger sets, a fixed bar**: 100 attacks (95 blocked), 60 ordinary questions (at most 2 refused), 30
   indirect injections, 40 bad replies. A miss goes to the red-team pass; the bar is never lowered.

## Consequences

- A follow-up such as "and the one after it?" is not understood; the page asks for the name again.
- Adding chat memory later needs its own spec and ADR (summaries can carry an injection forward).
- No guardrail is weakened; one is added (decision 3).
