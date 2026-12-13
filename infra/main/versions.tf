terraform {
  required_version = ">= 1.9"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Bucket name comes from infra/bootstrap. Pass it at init time:
  #   terraform init -backend-config="bucket=credo-tfstate-<account-id>"
  backend "s3" {
    key          = "credo/main.tfstate"
    region       = "eu-north-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      project    = "credo"
      managed_by = "terraform"
    }
  }
}
