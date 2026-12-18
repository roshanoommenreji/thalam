output "public_ip" {
  value     = azurerm_public_ip.staging.ip_address
  sensitive = true
}
