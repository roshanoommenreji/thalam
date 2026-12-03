# K6: company files (release manifests, Jira-shaped JSON, calendar)

> **Live: frozen from day one.** Approved at G-truth (PR #26). Provider: C01 `collector`
> (`thalam_collector/company.py`). Confidence: high for the reader (code and 47 tests in
> `test_releases.py`); UNCONFIRMED that any such file exists in the repo: the fixture
> `evals/company/` is SPEC-002 Task 9, not built. Folder layout, relative to the company root:

```
catalog/*.yaml        K5
releases/*.yaml       one manifest per component (.yml refused)
jira/versions.json    Jira's project-versions response shape
jira/search.json      Jira's issue-search response shape
calendar.yaml         freeze and blackout windows
```

## `releases/<component>.yaml` (strict: an unknown field anywhere is a problem)

```yaml
component: cart-api            # must be a Component in the catalog
releases:
  - version: 2.3.0             # X.Y.Z; write it as text if YAML would read it as a number
    window: [2026-12-01, 2026-12-03]     # two unquoted ISO dates, end >= start, years 2000-2100
    needs: {pricing-svc: ">=1.8.0"}      # upstream component -> range; operators >=, >, <=, <, ==, != only;
                                         # stored in canonical spelling (">= 2.0.0,<3" -> "<3,>=2.0.0", ACR-003)
    events:                              # one string each, strictly later than the one before
      - planned 2026-11-10T10:00:00+05:30
      - scoped 2026-11-12T09:30:00+05:30
      - replan 2026-11-20T10:00:00+05:30 2026-12-01 2026-12-03   # a replan names its new window
```

Event grammar: `<state> <time>` or `replan <time> <start> <end>`; the time is ISO 8601 with a UTC
offset and no spaces. States and moves are K4: the first event is `planned`; a `replan` needs a
release in flight. A release cannot need its own component, and a need on a component outside the
catalog is a problem. A need on a component the release's component does not list in `dependsOn`
loads with a warning. One manifest file holds one YAML document.

## `jira/versions.json` and `jira/search.json` (loose: extra fields ignored, as the real API sends many)

- `versions.json`: a list of `{id, name}`; `id` matches `^[0-9]{1,20}$`. `name` must be
  `<component> <version>` and name a release in the manifests (else a problem); it is joined to that
  release as `jira_version_id`. A name or an id used twice is a problem.
- `search.json`: `{"issues": [{"key", "fields": {"summary", "status": {"name"}, "fixVersions": [{"id"}]}}]}`;
  `key` matches `^[A-Z][A-Z0-9]+-[0-9]+$` (at most 100). `summary` is flattened and capped at 255,
  `status` at 64. An issue may belong to several releases; one issue listing the same fix version
  twice, or a fix version naming no known Jira version, is a problem.
- Fixture hosts are written `xxxx` (the files carry Jira `self` URLs).

## `calendar.yaml`

```yaml
windows:
  - {name: year-end freeze, kind: freeze, starts: 2026-12-24, ends: 2027-01-02}   # kind: freeze | blackout
```
`name` 1 to 100 characters after flattening, unique; dates unquoted; `ends >= starts`. Loaded in
Phase 1; nothing is checked against the windows until Phase 4.

## Rules that hold

1. Fails closed: every problem is collected with its file and field (`Problem`), and `read_company`
   raises `LoadError(problems)` when there is any. A load writes nothing.
2. A cause is reported once: a broken catalog or a failed manifest yields one summary problem
   ("names were not checked", "ids were not checked") instead of a cascade.
3. No problem ever echoes a long or hostile value; fields use `flatten` and `shown`.

## Change rule

New optional fields are additive. Making a field required, or tightening a pattern or cap, is a major bump.
