# Open items

Deferred decisions from the 2026-11-12 power-interruption check-up. Nothing
here is broken; each is an improvement waiting on a decision.

## 1. Move IoT devices off the main (marisol) network

Do this first. Items 2 and 3 only help devices that are actually on the IoT
network (10.47.3.0/24). The marisol pihole shows these on 10.47.2.0/24 instead,
where they can reach workstations and lab services:

| Device | MAC | IP (2026-11-12) | On marisol since |
|---|---|---|---|
| ~~Samsung Frame TV (via Sunroom AP)~~ **moved to IoT 2026-11-12, now 10.47.3.32 (see note)** | c0:23:8d:58:a8:86 | ~~10.47.2.66~~ | 2026-05-28 |
| Echo (was 10.47.3.27) | 08:a6:bc:e1:ad:0e | 10.47.2.58 | 2026-05-08 |
| Echo (was 10.47.3.31) | 48:78:5e:eb:61:e6 | 10.47.2.77 | 2026-05-26 |
| Amazon device (likely Echo or Fire TV) | 34:25:be:4a:e7:7b | 10.47.2.38 | 2026-04-14 |
| Amazon device | f4:03:2a:8e:b0:85 | 10.47.2.36 | 2026-04-14 |
| Amazon device | 48:78:5e:9a:fc:81 | 10.47.2.41 | 2026-04-14 |
| Amazon device | 48:78:5e:cb:41:15 | 10.47.2.67 | 2026-04-14 |
| Amazon device | 14:0a:c5:45:94:68 | 10.47.2.42 | 2026-04-14 |
| Amazon device | 0c:43:f9:d3:62:5d | 10.47.2.64 | 2026-04-14 |
| Amazon device | 8c:19:52:9b:ef:7a | 10.47.2.108 | 2026-06-02 |
| Amazon Smart Plug (AmazonPlug142K) | b4:e4:54:e0:bf:46 | 10.47.2.184 | 2026-04-14 |
| Amazon Smart Plug (AmazonPlug04W4) | 68:db:f5:c7:47:32 | 10.47.2.183 | 2026-04-14 |
| WiZ bulb (wiz_ed503a) | a8:bb:50:ed:50:3a | 10.47.2.60 | 2026-04-14 |
| WiZ bulb (wiz_cbd386) | a8:bb:50:cb:d3:86 | 10.47.2.59 | 2026-04-14 |
| Espressif board | 70:03:9f:63:53:bd | 10.47.2.61 | 2026-04-20 |
| Espressif board | 70:03:9f:5f:7a:72 | 10.47.2.63 | 2026-04-20 |
| Espressif board | e8:68:e7:4d:94:1b | 10.47.2.62 | 2026-04-20 |
| Espressif board | c4:dd:57:37:06:bf | 10.47.2.49 | 2026-05-02 |

Background:

- The two Echos switch between the IoT and main networks, probably because
  both Wi-Fi passwords are saved to the Amazon account ("Wi-Fi Simple
  Setup").
- The Samsung Frame rejoined IoT without asking for the passphrase, so it
  already had both networks saved and could fall back to marisol. To prevent
  that, either make it forget marisol (look for "Forget" under Settings →
  General → Network → Network Settings, or use Reset Network and rejoin only
  IoT), or rely on the marisol password change in step 2 below.
- After moving to IoT, check that the Frame's phone casting, SmartThings
  control and art uploads still work. If not, item 3 is where to add a pf rule
  allowing marisol to reach the TV.
- Deleting a saved password from the Amazon account only stops Amazon from
  handing it out again. It doesn't disconnect anything, because each device
  keeps its own credentials, and it doesn't cover non-Amazon devices (WiZ,
  Espressif, Samsung). The menu used to be Amazon account → Content & Devices
  → Preferences → Saved Wi-Fi Passwords, and may offer only "delete all".

Plan:

1. Delete the saved marisol password from the Amazon account.
2. Change the marisol Wi-Fi password in the UniFi controller. Every device
   that knows the old one drops off, so nothing can quietly stay on marisol.
3. Put the new password on personal devices only: phones, laptops,
   workstations.
4. Rejoin each IoT device to the IoT SSID in its own app:
   - Echos and Fire TVs: Alexa app → device → Wi-Fi Network → Change.
   - Amazon Smart Plugs: reset, then set up again in the Alexa app.
   - WiZ bulbs: WiZ app.
   - Espressif boards: the plug's own app (Smart Life/Tuya or similar).
   - Samsung Frame: the TV's network settings or SmartThings.
5. Verify: re-run the query below. No IoT vendors should remain on
   10.47.2.0/24.
6. Optional extra enforcement: block known IoT MACs from the main SSID in
   UniFi, or use MAC-based VLAN assignment.

To regenerate the device list, query the `network` table of `pihole-marisol`'s
`pihole-FTL.db` for IoT vendors (Amazon, WiZ, Espressif, Samsung, Vizio, Tuya).

## 2. IoT-only DNS blocklist (10.47.3.0/24)

Add a denylist applied only to the IoT pihole instances (`pihole-iot` on lab
and on pihole2), managed by the `pihole` role. Proposed in two groups so they
can be enabled independently:

- **Low risk:**
  - `tvinteractive.tv`: Vizio Inscape ACR / viewing-data collection. Also
    turn off "Viewing Data" in the TV's settings.
  - `atiads.tv`, `springserve.com`: TV ad servers. Gravity only covers
    `vid-io-iad.springserve.com`.
  - `o401343.ingest.sentry.io` and `o401343.ingest.us.sentry.io`: Vizio
    crash telemetry.
  - `tag.tapad.com`: cross-device ad tracking that links the TV to other
    devices in the household. Seen from the Vizio at power-on on 2026-11-12.
  - `samsungads.com`: Samsung Ads event logging
    (`tvp-ads-log.samsungads.com`), the Frame TV's most frequent lookup. Gravity
    already blocks `tvx.adgrx.com` (Samsung AdGear). Don't block
    `samsungqbe.com` or `samsungcloudsolution.com`, which the TV's services
    and apps use.
  - Gravity already blocks other Vizio ad and tracking domains:
    `vid-io-iad.springserve.com`, `ad.doubleclick.net`, `d.agkn.com`,
    `pi.ispot.tv` and `customerevents.netflix.com`.
- **Medium risk (test after enabling):**
  - `*.diagnostic.networking.aws.dev`: Echo network-measurement probes,
    about 45k lookups per Echo over 3 months.
  - `*.minerva.devices.a2z.com`, `unagi-na.amazon.com`: Amazon device and
    Prime Video telemetry.
- **Do not block:**
  - `www.google.com`, `connectivitycheck.gstatic.com`, `clients3.google.com`:
    the TV's connectivity check.
  - Generic `kinesis` / `firehose.*.amazonaws.com`: shared AWS endpoints.
  - `wiz.world`, `tuyaus.com`, Alexa, Spotify, Netflix: the devices need
    these to work.

## 3. Stop IoT devices bypassing the pihole

`roles/gateway-network/files/pf.conf` isolates the IoT network from the other
internal networks, but lets IoT devices reach any external resolver. Add the
following for `$vlan3`:

- redirect outbound TCP and UDP port 53 to the IoT pihole
- block port 853 (DNS over TLS)
- optionally, block known DNS-over-HTTPS endpoints

## 4. Email for westbathdigital.com via Proton Mail

The domain currently says it sends and receives no mail
(`terraform/dns/records.tf`): a null MX, `v=spf1 -all` and DMARC
`p=reject`. Those records must change as part of setting up mail. Until
then, any mail from the domain is rejected by design.

The Proton plan already covers custom domains; this is just setup work.
Proton's domain setup lists the exact records. Expect:

- a `protonmail-verification=…` TXT record on the domain
- MX `mail.protonmail.ch` and `mailsec.protonmail.ch`, replacing the null MX
- SPF including `_spf.protonmail.ch`, replacing `v=spf1 -all`
- three DKIM CNAMEs (`protonmail._domainkey` etc.)
- DMARC: start with `p=quarantine` or `p=none` plus reporting while testing,
  then return to `p=reject`

Manage all of these in `terraform/dns` (bootstrap token as in its README).
Only the `westbathdigital.com` apex and `_dmarc` are involved, so the
`home.westbathdigital.com` split-horizon zone and ACME are unaffected.

## 5. Automate `vpn.westbathdigital.com` (record + dynamic DNS)

The WireGuard tunnels work (see `docs/architecture.md`, Gateway). The phone
profiles use `vpn.westbathdigital.com:51820` (management, wg0) and `:51821`
(marisol, wg1). Today that A record was created by hand in the Cloudflare
dashboard (DNS only, TTL 5 min, not in `terraform/dns`). It points at the
gateway's WAN address, which comes from DHCP on `igc0` and can change; if it
does, the phone can't connect until the record is fixed by hand.

Two parts:

1. **Own the record in automation.** Either import it into `terraform/dns`
   (`terraform import cloudflare_dns_record.vpn <zone_id>/<record_id>`, with
   `lifecycle { ignore_changes = [content] }` so Terraform never reverts
   the address), or let the DDNS job below create it when missing and own
   it outright. The second keeps one owner for the record and is simpler.
   Pick one, so the two never fight.
2. **Dynamic DNS on the gateway.** An Ansible-managed script in the gateway
   roles, run from cron every few minutes (and/or a `dhcpleased` hook), that:
   - reads the `egress` IPv4 address (`ifconfig egress`), not a "what is my
     IP" web service;
   - compares it with the record via the Cloudflare API, and creates or
     updates it only when different (`proxied: false`, TTL 300);
   - logs changes to syslog, so `/var/log/messages` shows when the WAN
     address moved.

   Give it its own Cloudflare token: Zone Read + DNS Edit on
   `westbathdigital.com` only, no expiry, stored in
   `group_vars/gateway/vault.yml`. OpenBSD base has `ftp(1)` for HTTPS
   requests; `curl` and `jq` are in packages if parsing JSON gets awkward.
