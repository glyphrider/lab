# Token the lab host's ACME client uses to answer DNS-01 challenges.
#
# Cloudflare can't scope a token below a whole zone, so this token can edit
# any record in it. Keep it on one host (lab) and in ansible-vault only.

data "cloudflare_api_token_permission_groups_list" "dns_write" {
  name  = "DNS Write"
  scope = "com.cloudflare.api.account.zone"
}

data "cloudflare_api_token_permission_groups_list" "zone_read" {
  name  = "Zone Read"
  scope = "com.cloudflare.api.account.zone"
}

resource "cloudflare_api_token" "acme" {
  name = "acme-dns01-${local.lab_domain}"

  policies = [{
    effect = "allow"
    permission_groups = [
      { id = one(data.cloudflare_api_token_permission_groups_list.dns_write.result).id },
      { id = one(data.cloudflare_api_token_permission_groups_list.zone_read.result).id },
    ]
    resources = jsonencode({
      "com.cloudflare.api.account.zone.${local.zone_id}" = "*"
    })
  }]
}
