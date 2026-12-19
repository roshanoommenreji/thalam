# The session's root (SPEC-012): its own state, so destroying it can never destroy a guardrail or a
# secret. Run it through `make staging-up` and `make staging-down`.

terraform {
  required_version = ">= 1.11"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.14"
    }
  }
}

provider "azurerm" {
  resource_provider_registrations = "none"
  features {}
}

variable "key_vault_name" {
  type      = string
  sensitive = true
}

variable "ssh_from" {
  type      = string
  sensitive = true
}

variable "ssh_public_key" {
  type = string
}

variable "cluster" {
  type    = string
  default = "staging"
}

module "staging" {
  source         = "../../modules/staging-vm"
  key_vault_name = var.key_vault_name
  ssh_from       = var.ssh_from
  ssh_public_key = var.ssh_public_key
  cluster        = var.cluster
}

output "public_ip" {
  value     = module.staging.public_ip
  sensitive = true
}
