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

# Mail for the domain is hosted by Proton (docs/todo.md, Proton Mail):
# inbound goes to Proton's MX hosts, SPF authorizes Proton's senders and
# Proton signs with DKIM (records at the bottom). DMARC is p=quarantine while
# Proton mail is being tested; move it to p=reject once delivery is proven.
resource "cloudflare_dns_record" "mx_proton" {
  zone_id  = local.zone_id
  name     = var.domain
  type     = "MX"
  ttl      = 1
  content  = "mail.protonmail.ch"
  priority = 10
}

resource "cloudflare_dns_record" "mx_proton_sec" {
  zone_id  = local.zone_id
  name     = var.domain
  type     = "MX"
  ttl      = 1
  content  = "mailsec.protonmail.ch"
  priority = 20
}

resource "cloudflare_dns_record" "spf" {
  zone_id = local.zone_id
  name    = var.domain
  type    = "TXT"
  ttl     = 1
  content = "\"v=spf1 include:_spf.protonmail.ch ~all\""
}

resource "cloudflare_dns_record" "dmarc" {
  zone_id = local.zone_id
  name    = "_dmarc.${var.domain}"
  type    = "TXT"
  ttl     = 1
  content = "\"v=DMARC1; p=quarantine\""
}

# Proves to Proton that we own the domain (docs/todo.md, Proton Mail). It
# changes nothing about mail delivery; the no-mail records above still apply
# until the MX, SPF, DKIM and DMARC records for Proton replace them.
resource "cloudflare_dns_record" "protonmail_verification" {
  zone_id = local.zone_id
  name    = var.domain
  type    = "TXT"
  ttl     = 1
  content = "\"protonmail-verification=7a37489a37771acb578dbfe6ee591111b77b520f\""
}

# DKIM: Proton signs outgoing mail and publishes (and rotates) the keys under
# its own names; these CNAMEs point at them. DNS only: a proxied CNAME would
# hide the target and break DKIM lookups.
resource "cloudflare_dns_record" "dkim_proton" {
  for_each = toset(["protonmail", "protonmail2", "protonmail3"])

  zone_id = local.zone_id
  name    = "${each.key}._domainkey.${var.domain}"
  type    = "CNAME"
  ttl     = 1
  proxied = false
  content = "${each.key}.domainkey.dhwmjq5lhlvwz76hjjwa64dws7nmplpiwr4pcqjl2ip5iabdsxftq.domains.proton.ch"
}
