# K8: graph queries API (`thalam_shared.graph`)

> **Live: frozen from day one.** An internal Python API counts as a contract (approved at G-truth, PR #26). Provider: C03 `graph-queries`. Source: `services/shared/thalam_shared/graph.py`
> at `origin/main` 070b1aa (after PR 25, the THL-32 fix). The coordinator re-read `graph.py` after PR 25:
> the signatures and rule 4 below match it (`_ordered`, `release_order`, `must_ship_before`). Confidence: high.

Pure functions over one immutable snapshot. No database, no I/O, no model call.

```python
@dataclass(frozen=True) class Component: name: str; owner: str; retired: bool = False
@dataclass(frozen=True) class Need: component: str; spec: str                     # a range such as ">=1.8.0,<2"
@dataclass(frozen=True) class Release: component; version; state; window: tuple[date, date]; needs: tuple[Need, ...] = ()   # .label "c 1.2.3", .in_flight
@dataclass(frozen=True) class Window: name; kind; starts; ends
@dataclass(frozen=True) class Graph: components: Mapping[str, Component]; depends_on: Mapping[str, frozenset[str]]; releases: tuple[Release, ...]; windows: tuple[Window, ...] = ()

def make_graph(components, edges, releases, windows=()) -> Graph      # canonical order; refuses a malformed graph
def upstream(g, name) -> list[str]; def downstream(g, name) -> list[str]     # transitive over dependsOn
def prod_version(g, name) -> str | None            # highest version whose current state is "released"
def release(g, name, version) -> Release
def must_ship_before(g, name, version) -> Answer   # Answer(target, steps, satisfied, blockers)
def release_order(g) -> list[Release]              # every in-flight release after each release it needs
def parse_version(text) -> str; def parse_range(text) -> SpecifierSet
class GraphError(Exception); class UnknownName(LookupError)
```

## Rules that hold

1. `make_graph` raises `UnknownName` for an edge, release or need on an unknown component, and
   `ValueError` for: a need range that does not parse, a version that is not `X.Y.Z`, a component
   depending on itself, or two releases with one label. Versions are stored `X.Y.Z` (`1.0` becomes `1.0.0`).
2. Versions: ASCII digits only, at most 9 digits a part; ranges use only `>=, >, <=, <, ==, !=`
   (no epochs, pre-releases or local versions). A range is stored, compared and shown in
   `packaging`'s canonical spelling, so a multi-part range may read reordered (ACR-003).
3. `must_ship_before`: a need that `prod_version` satisfies is **satisfied**; otherwise the lowest
   in-flight release that satisfies it becomes a **step** and its own needs are followed; a need
   nothing satisfies, or one on a retired component, is a **blocker** with a reason that names the
   range and what prod runs. Steps come upstream first. A cancelled or rolled-back release is never a step.
4. Order (post PR 25, from SPEC-002 R10 and R11): `release_order` puts every in-flight release after each
   release it needs, and a lower in-flight version of a component comes before a higher one. A loop,
   including one that rule causes, is a `GraphError` naming the releases in the loop (releases, not
   components), starting from the smallest label. Ties order by component, then lowest version first
   (numerically, not as text).
5. Two graphs built from the same facts in any order compare equal.
6. **The readers of the graph (ACR-002; SPEC-002-R8, R12).**
   `thalam_shared.graph_read.load_graph(session) -> Graph` reads the six tables a Graph needs
   (not `release_item`) in the caller's transaction and builds it with `make_graph` and
   `lifecycle.current`. It never fetches free text (`description`, `summary`) and never commits or
   closes the transaction; the caller picks the role and the isolation level.
   `python -m thalam_shared.ask before <component> <version> | upstream <component> |
   downstream <component> | order` (`make ask`) reads as `thalam_reader` at REPEATABLE READ and
   answers with the functions above, no model. Exit codes: 0 answered; 3 answered with blockers,
   or the needs form a loop; 2 an unknown name, bad input or a missing setting; 1 Postgres
   unreachable, or the graph it holds cannot be read. It prints only names, versions, ranges,
   states and dates; typed input that is echoed goes through `repr()`.

## Change rule

Behaviour of the answer is what the pilot's gate relies on ("what must ship before cart-api 2.3"). Any
change to ordering, to what counts as satisfied or to a blocker's wording needs an ACR and changes `test_graph.py` first.
