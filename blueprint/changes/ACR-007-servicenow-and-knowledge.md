# ACR-007: a ServiceNow read and a Foundry IQ knowledge base (SPEC-006)

| Field | Value |
|---|---|
| Kind | minor (additive) |
| Version | ARCH-2.3 → ARCH-2.4 |
| Affects | K3, K9, K11, `docs/architecture/architecture.toml`, `blueprint/BASELINE.lock` |
| Impact | New setting names, four new make targets, one free search service, one new sweep check. No table, role, grant or existing command changes behaviour |
| Status | approved (Roshan approved SPEC-006 on 2026-12-13); applied to the contracts and the lock on 2026-12-13, in SPEC-006's last task |

## Why

SPEC-006 gives the chat two more places to read: ServiceNow, for a release's change request, and
Foundry IQ, for the company's written policies and runbooks (ADR-0012, point 3). Both are read only.

## Change

1. **K3:** `SERVICENOW_SEED_USER`, `SERVICENOW_SEED_PASSWORD` (the sandbox seeding script only),
   `SEARCH_ENDPOINT`, `SEARCH_QUERY_KEY` (the agent), `SEARCH_ADMIN_KEY` (the loader only) and
   `SEARCH_SERVICE_NAME` (Terraform). The existing `SERVICENOW_READ_*` names are now read by the agent
   as well as by `make sandboxes`.
2. **K9:** four targets, `snow-seed`, `snow-check`, `kb-load` and `kb-check`, making 33.
3. **K11:** one Foundry IQ service on the **free** SKU in `rg-thalam`, made by a new module
   (`infra/modules/knowledge`). `guardrails.json`'s sweep list gains `Microsoft.Search/searchServices`,
   and `azure_sweep.py` gains a check that every such service is on the free tier. Azure Policy
   already allowed the free SKU only. **One guardrail does widen**, by one value, with its ADR written first
   ([ADR-0019](../../docs/adr/0019-phase-2-servicenow-read-and-foundry-iq.md)): `eastus2` had no free search
   capacity, so `guardrails.json` gains `search_region` (`centralindia`) and `allowed_locations` gains the
   same value. The model, its capacity and every budget are untouched.
4. **Architecture:** the `change` and `policy` lookups, `servicenow` and `knowledge` readers, and the
   free search service appear in `architecture.toml`.

5. **Semantic search** is switched on once with `az search service update --semantic-search free`
   (Terraform's provider refuses it on a free service); the index carries a semantic configuration.

## What does not change

K1, K2. The agent role gains no grant and no component gains a write path (CLAUDE.md rule 3): the
agent holds the ServiceNow read user and the search query key. The seed user and the admin key are
used by two scripts a person runs, and a test fails if agent or gateway code names their settings.
The cost ceiling and every number in `guardrails.json` stay as they are.

## Alternatives considered

- **Vector search with an embedding deployment.** Needs a model deployment that Azure Policy forbids
  (only Claude Haiku 5.5 is allowed) and would change ADR-0014's arithmetic. Eight small files do not
  need it.
- **A model inside the knowledge base** (query planning, answer synthesis). A second model to cap,
  guard and pay for. The router's model already phrases every answer.
- **Basic tier.** About $74 a month; on CLAUDE.md's "never without a conversation" list.

## Migration

`make guardrails-plan`, then (with Roshan's go) `make guardrails-apply`; then `make kb-load`.

## Rollback

Delete the service and the module; `make azure-sweep` stays clean. Blank the settings and each
lookup says it is not configured.
