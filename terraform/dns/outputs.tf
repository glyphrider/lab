output "lab_domain" {
  value = local.lab_domain
}

output "acme_api_token" {
  description = "Copy into group_vars/lab/vault.yml as cloudflare_acme_api_token."
  value       = cloudflare_api_token.acme.value
  sensitive   = true
}

output "ddns_api_token" {
  description = "Copy into group_vars/gateway/vault.yml as vault_cloudflare_ddns_api_token."
  value       = cloudflare_api_token.ddns.value
  sensitive   = true
}
