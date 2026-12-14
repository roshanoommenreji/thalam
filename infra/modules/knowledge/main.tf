# Thalam's knowledge layer (SPEC-006-R6, ADR-0012 point 3): one Foundry IQ service on the FREE
# tier, and nothing else. Free costs $0 and is the only tier Azure Policy lets the resource group
# hold (guardrails.json, allowed_search_skus). Never raise it: Basic is about $74 a month and is on
# CLAUDE.md's "never without a conversation" list.
#
# The free tier shares hardware and has no managed identity, so the agent and the loader use keys:
# the query key (read only) for the agent, the admin key only for `make kb-load`. Keys are read
# with `az search` into .env, never written here. Microsoft may delete a free service after long
# inactivity; `make kb-load` rebuilds its content from the repo.

resource "azurerm_search_service" "knowledge" {
  name                = var.search_name
  resource_group_name = var.resource_group_name
  location            = var.location
  sku                 = "free"
  tags                = var.tags

  # The free tier has no replicas or partitions to set, and no managed identity.
  local_authentication_enabled = true
}
