# Both name values come from .env through scripts/ops/tf.py (TF_VAR_*), so none is in git (rule 6).

variable "search_name" {
  description = "The Foundry IQ (Azure AI Search) service's name, which is also its address."
  type        = string
  sensitive   = true

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-]{0,58}[a-z0-9]$", var.search_name))
    error_message = "search_name must be a resource name (lowercase letters, digits, hyphens), not a URL."
  }
}

variable "resource_group_name" {
  description = "Thalam's resource group, made by the guardrails module."
  type        = string
}

variable "location" {
  description = "The search region from guardrails.json; Azure Policy allows it (ADR-0019)."
  type        = string
}

variable "tags" {
  type = map(string)
}
