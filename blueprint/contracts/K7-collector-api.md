# K7: collector Python API (`thalam_collector`)

> **Live: frozen from day one.** An internal Python API counts as a contract (approved at G-truth, PR #26). Provider: C01 `collector`. Consumers today: only its own
> tests, the fixture test and the loader (rule 3, from ACR-001). Confidence: high.
> The package is installed as `thalam-collector` through `[tool.hatch.build.targets.wheel]` in `pyproject.toml`.

```python
# thalam_collector/problems.py
@dataclass(frozen=True) class Problem: file: str; field: str; message: str     # str() -> "file field: message"
class LoadError(Exception): problems: list[Problem]

# thalam_collector/catalog.py
def read_catalog(root: Path) -> tuple[Catalog, list[Problem]]       # K5; Catalog is partial if problems
def pydantic_problems(file: str, prefix: str, exc: ValidationError) -> list[Problem]

# thalam_collector/company.py
SUMMARY_CAP = 255
def read_company(root: Path) -> Company        # K6; raises LoadError when any problem; Company(catalog, releases, items, windows, warnings)
def to_graph(company: Company) -> thalam_shared.graph.Graph        # K8's make_graph, with each release's current state and window

# thalam_collector/files.py
MAX_FILE_BYTES = 1_048_576
def read_yaml(path: Path, rel: str) -> tuple[list[Any], list[Problem]]     # safe_load_all, repeated keys refused
def read_json(path: Path, rel: str) -> tuple[Any, list[Problem]]

# thalam_collector/text.py
def flatten(text: str, cap: int) -> str       # the one place untrusted text becomes plain
def shown(value: object, cap: int = 80) -> str
```

Records: `ReleaseRecord(component, version, needs, events, file, jira_version_id)`,
`ItemRecord(component, version, jira_key, summary, status)`, `WindowRecord(name, kind, starts, ends)`,
`CatalogComponent` (K5). All frozen dataclasses.

## Rules that hold

1. Reading never touches a database or the network. Only stdlib, PyYAML and Pydantic.
2. Untrusted text goes through `flatten` before it is stored or shown (CLAUDE.md rule 4).
3. **The loader (ACR-001, ACR-003; SPEC-002-R4/R6/R7).** `thalam_collector.load.load(session, company, *, now) -> Report`
   writes a `Company` into Postgres inside the caller's transaction as `thalam_loader`; a naive
   `now` raises `ValueError`. `Report` holds `added`, `updated`, `removed` (rows per table),
   `retired`, `revived` (component names) and `warnings`: counts and names only, never free text.
   Every check runs before the first write, and any problem raises `LoadError` with nothing
   written. History: a component that leaves the catalog is retired and keeps its releases, needs
   and events; the history check covers components still in the catalog; a back-dated event and a
   case-only rename are refused. Loads queue behind an advisory lock and compare instants in UTC.
   `python -m thalam_collector load <folder>` (`make load`) exits 0 loaded, 1 problems in the files,
   2 usage, a missing folder or a missing setting, 3 Postgres unreachable or refused, or any other
   database error (note: `make ask` uses 3 for "answered with blockers", K8 rule 6; Roshan kept the
   two apart on 2026-12-03). It prints only counts, names and warnings, at most 50 problems then
   `and N more`: never a URL, a password or free text from a file. A database error prints
   `load failed: <driver class>, SQLSTATE <s>`.

## Change rule

Removing or renaming a name above is an ACR. Adding a function is free.
