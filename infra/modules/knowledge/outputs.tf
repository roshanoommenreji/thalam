# The name only: no key and no address is printed (CLAUDE.md rule 6).

output "search_service" {
  value     = azurerm_search_service.knowledge.name
  sensitive = true
}
