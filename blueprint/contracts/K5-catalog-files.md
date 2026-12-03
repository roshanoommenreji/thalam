# K5: catalog files (Backstage `catalog-info.yaml` as the collector reads them)

> **Live: frozen from day one.** Approved at G-truth (PR #26). Provider: C01 `collector`
> (`thalam_collector/catalog.py`, `files.py`, `text.py`). Consumers: K6's `read_company`, and the
> future loader. Confidence: high for what the reader accepts (read from the code and 26 tests);
> UNCONFIRMED that any real catalog exists: the fixture folder `evals/company/` is not in the repo
> yet. Proof: `services/collector/tests/test_catalog.py`, `test_files.py`, `test_text.py`.

Input: every `*.yaml` file directly in `<company>/catalog/` (`.yml` is refused with a problem; other
extensions are ignored). A subfolder of `catalog/` is a problem, not skipped, and so is a file with
no document in it (empty, or comments only), because a component that silently drops out of the
catalog is retired by the next load (ACR-003). A file is at most 1 MiB, valid UTF-8, read with
`yaml.safe_load_all`, with a repeated mapping key refused at any depth.

| Kind | Required | Notes |
|---|---|---|
| `Group` | `apiVersion: backstage.io/v1alpha1`, `kind: Group`, `metadata.name` | other fields ignored |
| `Component` | the same, plus `spec.type`, `spec.lifecycle`, `spec.owner` | `spec.dependsOn` optional, at most 200 entries |

Other kinds (API, System, Resource, ...) are skipped. `kind` must be spelled exactly `Group` or
`Component`; a wrong case is a problem, not a skip. An empty `---` document is skipped.

## Rules (each failure is one `Problem(file, field, message)`)

1. `metadata.name`: `[A-Za-z0-9]+([-_.][A-Za-z0-9]+)*`, at most 63 characters; `type` and `lifecycle`
   use the same pattern. Names compare case-insensitively; a second definition is a problem.
2. `metadata.namespace` must be absent or `default`.
3. `spec.owner` must name a Group in the catalog: `group:name`, `group:default/name` or `name`.
4. Each `spec.dependsOn` entry must be `component:<name>` (or with `default/`), name a Component in
   the catalog, and not be the component itself. An unknown target fails the load: a dropped edge
   would make "must ship before" silently wrong.
5. `metadata.description` is flattened to one line of plain text (no control, format or separator
   characters; the joiners that spell Malayalam letters are kept) and capped at 1,000 characters. A
   missing or null description is `""`.
6. No catalog file, or no Component in the catalog, is a problem. A hostile file is one problem and
   the other files still load; the Catalog is then partial and **must not be loaded**.

Output: `Catalog(components: tuple[CatalogComponent, ...], groups: frozenset[str])`, where
`CatalogComponent = (name, owner, type, lifecycle, description, depends_on, file, where)`.

## Change rule

Accepting a new kind or field is additive (minor ACR). Tightening any rule above, or changing a
cap, can make a previously good catalog fail: that is a major bump.
