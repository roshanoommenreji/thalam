# K7: collector Python API (`thalam_collector`)

> **Live: frozen from day one, if Roshan agrees an internal Python API is a contract** (this is
> one of the questions on `../g-truth.md`). Provider: C01 `collector`. Consumers today: only its own
> tests. Tomorrow: the loader (Task 8) and the fixture test (Task 9). Confidence: high.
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
3. Not built yet, and so not in this contract: `thalam_collector.load` and `python -m thalam_collector`
   (Task 8, SPEC-002-R4/R6/R7). They get their own contract text when they merge.

## Change rule

Removing or renaming a name above is an ACR. Adding a function is free.
