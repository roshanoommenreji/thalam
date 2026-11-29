# K4: the release life cycle (`thalam_shared.lifecycle`)

> **Live: frozen from day one.** Approved at G-truth (PR #26). Provider: C02 `release-store`
> (`services/shared/thalam_shared/lifecycle.py`). Used by K1's CHECK constraints, the collector and
> the graph queries. Confidence: high. There is no `lifecycle` test file of its own: it is
> exercised through `test_releases.py`, `test_graph.py` and `test_migrations.py` (see
> `../as-is/characterisation.md`).

```python
STATES = ("planned", "scoped", "ready", "change_approved", "deploying", "verifying",
          "released", "rolled_back", "cancelled")
NOT_IN_FLIGHT = frozenset({"released", "rolled_back", "cancelled"})

def allowed(previous: str | None, new: str) -> bool: ...
@dataclass(frozen=True)
class Event: kind: str; at: datetime; state: str | None = None; window: tuple[date, date] | None = None
def current(events: Iterable[Event]) -> tuple[str, tuple[date, date]]: ...   # ValueError if none
```

## Moves (`allowed`)

- first event: only `planned` (`previous is None`);
- forward one step at a time: `planned → scoped → ready → change_approved → deploying → verifying → released`;
- `cancelled` may follow `planned`, `scoped`, `ready` or `change_approved`;
- `rolled_back` may follow `deploying`, `verifying` or `released`;
- nothing else, including staying in the same state.

## Events

- `kind` is `"state"` or `"replan"`. A `planned` event carries the window; a `replan` event moves it
  and has no state. `at` is timezone-aware.
- `current(events)` sorts by `at` and returns the latest state and the latest window; it raises
  `ValueError` when there is no state or no window.
- A release is **in flight** when its current state is not in `NOT_IN_FLIGHT`.

## Change rule

Adding a state edits `STATES`, the migration's copy of the list (K1) and this file together: an ACR
and a new Alembic revision. The two copies are compared by a test.
