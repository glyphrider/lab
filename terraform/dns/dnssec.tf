# With Cloudflare Registrar, enabling DNSSEC here also publishes the DS
# record at the registry, so nothing has to be done at a separate registrar.
resource "cloudflare_zone_dnssec" "this" {
  zone_id = local.zone_id
  status  = "active"
}
