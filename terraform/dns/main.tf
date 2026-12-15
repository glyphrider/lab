terraform {
  required_version = ">= 1.10"

  # Shared state bucket for all projects, one key per project. Credentials come
  # from AWS_PROFILE (run as the terraform or admin AWS profile).
  backend "s3" {
    bucket       = "terraform-state-475727583260"
    key          = "lab/dns/terraform.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.29"
    }
  }
}

# Authenticates with the CLOUDFLARE_API_TOKEN environment variable (the
# bootstrap token described in README.md).
provider "cloudflare" {}

# The zone is created by Cloudflare Registrar when the domain is registered,
# so Terraform reads it rather than managing it.
data "cloudflare_zone" "this" {
  filter = {
    name = var.domain
  }
}

locals {
  zone_id    = data.cloudflare_zone.this.id
  lab_domain = "${var.lab_subdomain}.${var.domain}"
}
