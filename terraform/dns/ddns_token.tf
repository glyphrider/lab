# Token the gateway's DDNS job uses to keep vpn.<domain> pointed at the WAN
# address (roles/ddns). Same permissions as the ACME token, and zone-wide for
# the same reason, but a separate token so each host's can be revoked alone.
resource "cloudflare_api_token" "ddns" {
  name = "ddns-gateway-${var.domain}"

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
