# With Cloudflare Registrar, enabling DNSSEC here also publishes the DS
# record at the registry, so nothing has to be done at a separate registrar.
resource "cloudflare_zone_dnssec" "this" {
  zone_id = local.zone_id
  status  = "active"

  # TEMPORARY (docs/todo.md, DNSSEC): Cloudflare reports "pending" until the
  # DS record appears in .com, and re-sending "active" risks restarting the
  # 1-2 day scan-and-submit cycle. Remove this block once it reports active.
  lifecycle {
    ignore_changes = [status]
  }
}
