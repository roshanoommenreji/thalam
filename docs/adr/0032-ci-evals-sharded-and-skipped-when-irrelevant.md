# ADR-0032 — Shard the evals four ways, and skip them when nothing they read changed

- **Status:** Accepted (Roshan asked for a faster CI, 2026-12-24)
- **Date:** 2026-12-24
- **Deciders:** Roshan
- **Story:** THL-8 · [ADR-0005](0005-layered-guardrails.md)

## Context

The `evals` job took 25 to 40 minutes on every pull request. A look at the job on 2026-12-24 showed 31 of
its 32 minutes were the 23 chat cases: a 3-billion-parameter model on a CPU runner, about 80 seconds a
case. The larger screen sets added about 30 seconds. Setup is 1.5 minutes. Documents-only pull requests
(a lab, a journal entry, a digest pin) waited the same time for a result that could not change.

## What real teams do

1. **Path filters:** run a heavy job only when files it depends on changed; always run the full set on the
   main branch as the backstop.
2. **Sharding:** split a slow suite across parallel runners (a matrix); the wall time is the slowest
   shard.
3. **A faster or smaller model, or fewer cases.** Cuts what the evals prove, so only as a last resort.
4. **A larger paid runner.** Costs money for a CPU-bound model; a public repository gets 4 cores free.

## Decision

1. **Path filter** (option 1), as a `changes` job: a pull request that touches only `docs/`, `deploy/`,
   `infra/`, `web/`, a markdown file, `.env.example` or the calendar skips the evals. Anything else,
   every push to `main` and every manual run takes the full path. The list names what is safe to skip; an
   unknown file runs the evals.
2. **Four shards** (option 2) by case position (`evals/conftest.py`), with no new dependency. Unset, the
   suite runs whole, as it does on a laptop.
3. **The required check keeps its name.** The ruleset on `main` requires a check called `evals`. The
   shards are named `evals shard N/4`, and a small job still named `evals` passes when every shard
   passed or was skipped on purpose, and fails when a shard failed or was cancelled, or `changes`
   failed. Nothing is weakened: the same cases and bars run on every code change; the timeout falls
   from 50 to 30 minutes because a shard is about a quarter of the work.

## Consequences

- A pull request that changes code waits about 10 minutes, not 32. A docs pull request waits for
  `test`, about 3 minutes.
- Four runners each pay about 1.5 minutes of setup, so total runner time rises; the repository is public
  and Actions are free.
- If a docs file ever feeds an eval (a spec the evals read), add its path to the "not safe to skip" side
  by narrowing the list in `.github/workflows/ci.yml`.
