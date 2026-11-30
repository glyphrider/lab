terraform {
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
