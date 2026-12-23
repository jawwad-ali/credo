variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "run_servers" {
  description = <<-DESC
    true: a work session, with everything that bills by the hour (NAT gateway, two
    servers, database, CloudFront). false: only the free parts stay (network, image
    registry, roles). Apply with false to end a session.
  DESC
  type        = bool
  default     = false
}

variable "image_tag" {
  description = "ECR image tag both servers boot with: the git commit SHA of the build."
  type        = string
  default     = ""

  validation {
    condition     = !var.run_servers || can(regex("^[0-9a-f]{40}$", var.image_tag))
    error_message = "run_servers needs image_tag: the 40-character commit SHA of an image in ECR."
  }
}

variable "app_instance_type" {
  description = "t3.small (2 GB): the API, workers, Kafka and Redis."
  type        = string
  default     = "t3.small"
}

variable "web_instance_type" {
  description = "t3.micro (1 GB): Nginx and the dashboard."
  type        = string
  default     = "t3.micro"
}

variable "compose_version" {
  description = "Docker Compose release installed on the servers (checked against its SHA-256)."
  type        = string
  default     = "v5.8.1"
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

variable "reconciliation_schedule" {
  description = "When the ledger is checked, in UTC. 02:00 gives the day's late payments time to arrive."
  type        = string
  default     = "cron(0 2 * * ? *)"
}
