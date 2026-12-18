# policy/

Thalam's one action policy, `policy.rego`, and its tests, `policy_test.rego`
([SPEC-007](../docs/specs/SPEC-007-phase-3-proposals-policy-and-executor.md), Kaval ADR-0017).

- **Evaluated by** `opa eval`, through `services/shared/thalam_shared/policy.py`. The agent asks
  when it files a proposal; the executor asks again before every step, with the graph as it is
  then. One file, so there is no second copy to drift.
- **Two classes, no third.** `ask` (a person approves) and `never` (refused, filed as `refused`).
  There is no `auto`. A class of action earns `auto` by a later ADR, after a track record.
- **`never` covers** a release inside a freeze or blackout window (`freeze`), a release already
  `released`, `rolled_back` or `cancelled` (`state_final`), and a successful close without a
  post-release check (`no_post_release_check`).
- **The close steps** (SPEC-011: `jira.release_version`, `servicenow.close_change`,
  `rollback.recommend`) need the release in `verifying` (`not_verifying`) and the watch run they
  cite: healthy and under an hour old to close as successful (`watch_not_healthy`, `watch_stale`),
  degraded to close with issues (`watch_not_degraded`). They are **exempt from `freeze`**: a release
  already in production must be closable.
- **It fails closed.** A step it does not know or an input it cannot read is `never`/`unknown`,
  and the Python caller turns a missing, slow or broken `opa` into `never`/`unavailable`. The Rego
  tests caught a real hole while this was written: `not input.step in known_steps` does not hold
  when `step` is missing, so an empty input looked allowed. The rules now test readability with
  helper rules instead.

Run the tests with `make policy-test` (after `make opa-install`).
