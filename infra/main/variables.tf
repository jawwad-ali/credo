variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "github_repo_sub" {
  description = "GitHub OIDC subject for the deploy role (immutable repo + owner IDs, main branch only)."
  type        = string
  default     = "repo:jawwad-ali@33836051/credo@1483965774:ref:refs/heads/main"
}

variable "budget_alert_email" {
  description = "Where budget alerts go. Keep this out of git: set it in terraform.tfvars (gitignored)."
  type        = string
  sensitive   = true
}
