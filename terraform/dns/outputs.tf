output "lab_domain" {
  value = local.lab_domain
}

output "acme_api_token" {
  description = "Copy into group_vars/lab/vault.yml as cloudflare_acme_api_token."
  value       = cloudflare_api_token.acme.value
  sensitive   = true
}
