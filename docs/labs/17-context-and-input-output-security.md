# Lab 17: a bounded prompt, labels that survive, and replies that are checked

> **Status 2026-12-24:** SPEC-018-R1 to R3, R5 and R6 are proved by tests that run with no model and no
> VM. R4 (the larger screen sets) runs in CI's `evals` job. R7, the live check on the VM, is _not run yet_.

What this proves: the text a model reads is capped, never loses the "this is data" label when it is
cut, carries nothing from an earlier turn, and a reply that holds a link, an unknown name or a
credential-shaped string is not shown. [SPEC-018](../specs/SPEC-018-phase-8-context-and-input-output-security.md),
[ADR-0031](../adr/0031-phase-8-prompt-budget-and-reply-checks.md).

## Run it

```
uv run pytest -q services/agent/tests/test_prompt_budget.py services/agent/tests/test_indirect_injection.py services/agent/tests/test_reply_checks.py
make screen-models && uv run pytest -q evals/screen/test_screen_large_sets.py -s   # needs several GB of memory
```

The second command prints the score and every miss. On a small laptop let CI run it.

## Live check on the VM (SPEC-018-R7)

_not run yet_

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| A good summary is missing but the facts card shows | The reply check dropped it (a link-like word, a long unbroken string); the verdict is in the audit row. |
| `PROMPT_MAX_CHARS` has no effect | A value under 1000 is ignored and the default holds. |
