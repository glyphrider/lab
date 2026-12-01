# Cloudflare DNS Terraform Config

Manages the lab's public domain on Cloudflare (registrar and DNS) with the
[cloudflare/cloudflare](https://registry.terraform.io/providers/cloudflare/cloudflare/latest)
v5 provider.

Internal hostnames (`lab.<lab_subdomain>.<domain>`, `jellyfin.…`, etc.) are **not**
published here. They resolve only in the split-horizon unbound on the gateway
and lab (see `docs/architecture.md`). Public DNS for the lab subdomain holds
nothing but the short-lived `_acme-challenge` TXT records written during
certificate issuance.

## What is managed

- **DNSSEC** — signed by Cloudflare; Cloudflare Registrar publishes the DS record
- **CAA** — only Let's Encrypt may issue for the domain
- **Mail records** — Proton Mail: MX, SPF (`include:_spf.protonmail.ch`),
  three DKIM CNAMEs, and DMARC `p=quarantine` while testing (to become
  `p=reject`; see docs/todo.md)
- **ACME API token** — `DNS Write` + `Zone Read` on this zone only, used by the
  lab's ACME client for DNS-01 challenges
- **DDNS API token** — same permissions, used by the gateway's `ddns` role to
  keep `vpn.<domain>` pointed at the WAN address. That A record itself is owned
  by the DDNS job, not Terraform, so the two never fight over it

The zone itself is created by Cloudflare Registrar when the domain is registered;
Terraform only reads it (`data "cloudflare_zone"`).

## Bootstrap token

Terraform needs its own token, created by hand in the dashboard
(**My Profile → API Tokens → Create Token → Custom token**):

| Permission | Why |
|---|---|
| Zone → Zone → Read | look up the zone |
| Zone → DNS → Edit | records |
| Zone → Zone Settings → Edit | DNSSEC |
| User → API Tokens → Edit | create the ACME token |

Restrict **Zone Resources** to the one zone. If `apply` returns a 403 on any
resource, the dashboard's permission names may have shifted; add the missing
one rather than widening the scope to all zones.

## Usage

```bash
cd terraform/dns
export CLOUDFLARE_API_TOKEN=...   # bootstrap token
echo 'domain = "example.net"' > terraform.tfvars
terraform init
terraform plan
terraform apply

# Hand the ACME token to Ansible
terraform output -raw acme_api_token   # paste into group_vars/lab/vault.yml
                                       # as cloudflare_acme_api_token
terraform output -raw ddns_api_token   # paste into group_vars/gateway/vault.yml
                                       # as vault_cloudflare_ddns_api_token
```

## State

State is local (`terraform.tfstate`, gitignored), like `terraform/switch`. It
contains the ACME and DDNS tokens in plaintext, so treat the file as a secret.
To rotate a token: `terraform apply -replace=cloudflare_api_token.acme` (or
`.ddns`), then update the vault and re-run the role that uses it.

## Why the tokens are zone-wide

Cloudflare tokens can't be scoped below a whole zone, so the ACME token could
edit any record, not just `_acme-challenge`, and the DDNS token any record, not
just `vpn`. To limit the exposure, each token lives on one host only: the ACME
token on lab, which issues a wildcard certificate for the other services, and
the DDNS token on the gateway.
