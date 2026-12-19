# The session's VM (SPEC-012, ADR-0025): created by `make staging-up`, deleted by `make staging-down`,
# by the brake, or both. Numbers come from guardrails.json; the policy refuses anything else.

terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.14"
    }
  }
}

locals {
  n    = jsondecode(file("${path.module}/../azure-guardrails/guardrails.json"))
  h    = local.n.hosting
  tags = local.n.tags
  k3s = {
    url    = "https://github.com/k3s-io/k3s/releases/download/v1.35.5%2Bk3s1/k3s-arm64"
    sha256 = "aced90bea6a4e025abef4cf6db7d8cc316a7d20a2b963f809852a37f2b9dbc03"
  }
  flux = {
    url      = "https://github.com/fluxcd/flux2/releases/download/v2.10.2/flux_2.10.2_linux_arm64.tar.gz"
    sha256   = "08465ab8689552fa14cf595e83ce643f2a8576eb8b01251d7d7e5604302a82c6"
    repo_url = "https://github.com/roshanoommenreji/thalam"
  }
}

data "azurerm_resource_group" "thalam" {
  name = local.n.resource_group
}

data "azurerm_key_vault" "thalam" {
  name                = var.key_vault_name
  resource_group_name = data.azurerm_resource_group.thalam.name
}

resource "azurerm_virtual_network" "staging" {
  name                = "${local.h.vm_name}-net"
  location            = data.azurerm_resource_group.thalam.location
  resource_group_name = data.azurerm_resource_group.thalam.name
  address_space       = ["10.20.0.0/24"]
  tags                = local.tags
}

resource "azurerm_subnet" "staging" {
  name                 = "vm"
  resource_group_name  = data.azurerm_resource_group.thalam.name
  virtual_network_name = azurerm_virtual_network.staging.name
  address_prefixes     = ["10.20.0.0/27"]
}

# One way in: SSH from one address (SPEC-012-R7). Everything else inbound is Azure's default deny.
resource "azurerm_network_security_group" "staging" {
  name                = "${local.h.vm_name}-nsg"
  location            = data.azurerm_resource_group.thalam.location
  resource_group_name = data.azurerm_resource_group.thalam.name
  tags                = local.tags

  security_rule {
    name                       = "ssh-from-one-address"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "22"
    source_address_prefix      = var.ssh_from
    destination_address_prefix = "*"
  }
}

resource "azurerm_public_ip" "staging" {
  name                = "${local.h.vm_name}-ip"
  location            = data.azurerm_resource_group.thalam.location
  resource_group_name = data.azurerm_resource_group.thalam.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_network_interface" "staging" {
  name                = "${local.h.vm_name}-nic"
  location            = data.azurerm_resource_group.thalam.location
  resource_group_name = data.azurerm_resource_group.thalam.name
  tags                = local.tags

  ip_configuration {
    name                          = "primary"
    subnet_id                     = azurerm_subnet.staging.id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.staging.id
  }
}

resource "azurerm_network_interface_security_group_association" "staging" {
  network_interface_id      = azurerm_network_interface.staging.id
  network_security_group_id = azurerm_network_security_group.staging.id
}

resource "azurerm_linux_virtual_machine" "staging" {
  name                            = local.h.vm_name
  location                        = data.azurerm_resource_group.thalam.location
  resource_group_name             = data.azurerm_resource_group.thalam.name
  size                            = local.h.vm_size
  admin_username                  = "thalam"
  disable_password_authentication = true
  network_interface_ids           = [azurerm_network_interface.staging.id]
  # `cluster` says which environment this session is, so one is not silently replaced by the other.
  tags = merge(local.tags, { cluster = var.cluster })

  admin_ssh_key {
    username   = "thalam"
    public_key = var.ssh_public_key
  }

  os_disk {
    name                 = "${local.h.vm_name}-disk"
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = local.h.os_disk_gb
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server-arm64"
    version   = "latest"
  }

  identity {
    type = "SystemAssigned"
  }

  custom_data = base64encode(templatefile("${path.module}/cloud-init.yaml", {
    boot       = filebase64("${path.module}/files/boot.py")
    deallocate = filebase64("${path.module}/files/deallocate.py")
    config = base64encode(jsonencode({
      vault      = var.key_vault_name
      secrets    = jsondecode(file("${path.module}/secrets.json"))
      k3s_url    = local.k3s.url
      k3s_sha256 = local.k3s.sha256
      # Flux installs the app from this public repository (SPEC-015). No credential.
      flux_url    = local.flux.url
      flux_sha256 = local.flux.sha256
      repo_url    = local.flux.repo_url
      cluster     = var.cluster
    }))
    max_hours = local.h.max_hours
  }))

  depends_on = [azurerm_network_interface_security_group_association.staging]
}

# The VM's identity may read the vault and turn this one VM off. Nothing else (SPEC-012-R5, R8).
resource "azurerm_role_assignment" "secrets" {
  scope                = data.azurerm_key_vault.thalam.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_linux_virtual_machine.staging.identity[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "self_off" {
  scope                = azurerm_linux_virtual_machine.staging.id
  role_definition_name = "Thalam self deallocate"
  principal_id         = azurerm_linux_virtual_machine.staging.identity[0].principal_id
  principal_type       = "ServicePrincipal"
}
