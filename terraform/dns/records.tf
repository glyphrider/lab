# Only Let's Encrypt may issue certificates for this domain (and, by
# inheritance, every name under it).
resource "cloudflare_dns_record" "caa" {
  zone_id = local.zone_id
  name    = var.domain
  type    = "CAA"
  ttl     = 1 # automatic
  data = {
    flags = 0
    tag   = "issue"
    value = "letsencrypt.org"
  }
}

# The domain sends and receives no mail. Publishing that stops others from
# spoofing it: a null MX (RFC 7505), an SPF record that authorizes no sender,
# and a DMARC policy that rejects whatever fails.
resource "cloudflare_dns_record" "null_mx" {
  zone_id  = local.zone_id
  name     = var.domain
  type     = "MX"
  ttl      = 1
  content  = "."
  priority = 0
}

resource "cloudflare_dns_record" "spf" {
  zone_id = local.zone_id
  name    = var.domain
  type    = "TXT"
  ttl     = 1
  content = "\"v=spf1 -all\""
}

resource "cloudflare_dns_record" "dmarc" {
  zone_id = local.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  ttl     = 1
  content = "\"v=DMARC1; p=reject;\""
}
