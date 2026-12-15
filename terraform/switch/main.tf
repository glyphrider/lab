terraform {
  required_version = ">= 1.10"

  # Shared state bucket for all projects, one key per project. Credentials come
  # from AWS_PROFILE (run as the terraform or admin AWS profile).
  backend "s3" {
    bucket       = "terraform-state-475727583260"
    key          = "lab/switch/terraform.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = true
  }

  required_providers {
    iosxe = {
      source  = "CiscoDevNet/iosxe"
      version = "~> 0.5"
    }
  }
}

provider "iosxe" {
  host     = "192.168.1.253"
  username = var.switch_username
  password = var.switch_password
  insecure = true
}
