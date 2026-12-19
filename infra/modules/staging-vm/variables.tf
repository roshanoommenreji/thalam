variable "key_vault_name" {
  type      = string
  sensitive = true
}

variable "ssh_from" {
  description = "The one address that may reach SSH, as a /32."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^([0-9]{1,3}\\.){3}[0-9]{1,3}/32$", var.ssh_from))
    error_message = "ssh_from must be one IPv4 address followed by /32."
  }
}

variable "ssh_public_key" {
  type = string
}

variable "cluster" {
  description = "Which environment this session is: Flux applies deploy/clusters/<cluster>."
  type        = string
  default     = "staging"

  validation {
    condition     = contains(["staging", "prod"], var.cluster)
    error_message = "cluster must be staging or prod."
  }
}
