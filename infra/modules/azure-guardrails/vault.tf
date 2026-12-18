# The Key Vault (SPEC-012-R8, ADR-0025). It lives with the guardrails, not with the VM, so deleting a
# session's VM deletes no secret. Access is by Azure roles only: no access policies.

data "azurerm_client_config" "current" {}

resource "azurerm_key_vault" "thalam" {
  name                       = var.key_vault_name
  location                   = azurerm_resource_group.thalam.location
  resource_group_name        = azurerm_resource_group.thalam.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  tags                       = local.tags

  depends_on = [azurerm_resource_group_policy_assignment.guardrails]
}

# What the session's VM may do to itself (SPEC-012-R5). Defined here, assigned per session on the
# one VM by infra/modules/staging-vm.
resource "azurerm_role_definition" "self_off" {
  name        = "Thalam self deallocate"
  scope       = azurerm_resource_group.thalam.id
  description = "Deallocate the VM it is assigned on (ADR-0025)."

  permissions {
    actions = ["Microsoft.Compute/virtualMachines/deallocate/action"]
  }

  assignable_scopes = [azurerm_resource_group.thalam.id]
}

# Whoever applies the guardrails puts the secrets in (scripts/ops/vault_push.py).
resource "azurerm_role_assignment" "vault_owner" {
  scope                = azurerm_key_vault.thalam.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}
