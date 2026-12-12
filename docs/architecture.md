# Architecture

Implementation detail for the roles in this repo. See `CLAUDE.md` for the
host list, commands, and secrets inventory.

## Network layout

The lab server has a layered bridge stack:
- `management0` — bridges to physical NIC, VLAN 1 (192.168.1.0/24)
- `marisol0` — VLAN 2 (10.47.2.0/24), guest/media network
- `iot0` — VLAN 3 (10.47.3.0/24), IoT network

Podman containers attach to macvlan networks parented on these bridges (managed by the `podman-macvlan` role). Each macvlan network is created as an external network and shared across compose stacks.

The pihole2 Pi uses VLAN subinterfaces directly on eth0 (no bridges needed — no VMs or macvlan):
- `eth0` — 192.168.1.251/24 (management, untagged)
- `eth0.2` — 10.47.2.251/24 (marisol)
- `eth0.3` — 10.47.3.251/24 (IoT)

## DNS (split-horizon)

Unbound on the gateway uses views to return different records per VLAN:
- `management` view: full internal hostnames for 192.168.1.0/24 and 127.0.0.0/8
- `marisol` view: only marisol-VLAN-relevant hosts for 10.47.2.0/24
- `iot` view: only IoT-VLAN-relevant hosts for 10.47.3.0/24
- `work` view: gateway only for 10.47.4.0/24 (isolated VLAN, no containers)

`unbound_views`, `unbound_local_zone`, and `unbound_access_control` are defined in `group_vars/all/vars.yml` and shared between the gateway `unbound` role and the lab `unbound-container` role.

`unbound_local_zone` is `lab_domain` (`home.westbathdigital.com`, public domain managed in `terraform/dns/`).

Each lab pihole instance uses its own VLAN's unbound interface as primary upstream and the backup unbound container (`.254`) as secondary, so DNS views work correctly on both. The pihole2 instances use the gateway unbound plus a local unbound container on the Pi (see below) — nothing on the lab host — so they keep working when lab is down. Pihole containers also set `dns:` in their compose service to the primary upstream, ensuring the gravity update check uses the correct resolver.

DHCP advertises two DNS servers per subnet — primary (`.5`) on lab and secondary (`.251`) on pihole2. The lab piholes use the gateway unbound (`.1`) as primary upstream and the lab unbound container (`.254`) as secondary; pihole2 uses the gateway (`.1`) and its own local unbound. The piholes run dnsmasq with `strict-order`, so the backup unbound is used only when the gateway doesn't answer. Without it dnsmasq favours whichever upstream answers fastest, and the backup containers' instant cached SERVFAILs won that race: a VLAN's queries moved to the backup for minutes at a time, and several percent failed (SERVFAIL rates of 2–15% against 0.1–0.2% for the gateway when the lab piholes forwarded to it). The unbound containers set `log-servfail: yes`, so `podman logs unbound` shows the reason for each SERVFAIL, and `do-ip6: no`, since they have no IPv6 route.

## Pihole

Two deployments, same role (`roles/pihole`), different `pihole_network_type`:

**Lab (macvlan mode):** Three containers (one per VLAN) each with a dedicated macvlan IP. Defined in a single compose file from `roles/pihole/templates/pihole.yml.j2`. First-run password initialization is gated by a sentinel dotfile at `/var/lab/.{{ name }}-password-initialized`.

**pihole2 / Pi (bridge mode):** Three containers (one per VLAN) using podman port publishing with per-IP binding (`192.168.1.251:53`, `10.47.2.251:53`, `10.47.3.251:53`). No macvlan needed. Requires `FTLCONF_dns_listeningMode: all` since clients arrive with their original source IP after DNAT. Configured via `group_vars/pi/vars.yml`.

**API network (lab only).** The lab host can't reach its own macvlan containers on VLANs 2 and 3 (only management has a host shim, `mgmt0-shim`). The lab pihole containers therefore also join `pihole-api` (`pihole_api_network` in `group_vars/lab/vars.yml`; 172.16.3.0/24, `.11`–`.13` from each instance's `api_ip`), so the pihole query exporter in the monitoring stack can reach their web API. The network is `--internal` (no route out, so it doesn't change the containers' default route) and `--disable-dns`. The pihole role creates it outside compose, so neither stack's `down` removes it.

TLS: every pihole container mounts `pihole_cert_dest` (`/var/lab/certs/PiHole.pem`, chain then key) as `/etc/pihole/tls.pem`. ACME writes that file (an `acme_targets` `pem` entry: `roles/acme` on lab, `roles/acme-client` on pihole2); the role has no static fallback.

## Unbound container

The `unbound-container` role runs a custom Alpine+unbound container on the lab host, providing a backup recursive resolver for all three VLANs. It attaches to all three macvlan networks:
- `192.168.1.254` (management)
- `10.47.2.254` (marisol)
- `10.47.3.254` (iot)

**On the Pi:** the same role runs one unbound container attached to three private podman bridge networks (`pi-management-dns` 10.89.1.0/24, `pi-marisol-dns` 10.89.2.0/24, `pi-iot-dns` 10.89.3.0/24; unbound is `.2` on each). Each pihole2 container joins only its VLAN's network and uses that unbound (`.2`) as its second upstream. Because pihole queries arrive from the private network rather than the VLAN, `unbound_container_instances` entries with a `subnet` and `view` map that subnet to the matching view (`access-control-view`). The networks are created by the role, so it must run before `pihole` (`pi.yml` orders it that way).

The container uses the same split-horizon view config as the gateway (shared via `group_vars/all/vars.yml`). The image is built locally from `roles/unbound-container/files/Containerfile` using Alpine + unbound + bind-tools. DNSSEC validation is disabled in the container (no `auto-trust-anchor-file`) — the gateway handles that.

**One default route.** Podman gives the container a default route on every network it joins (three on each host). With several, Linux moves outbound traffic between them, and on lab a recursive query that left through the marisol or IoT VLAN with the wrong source was dropped by the gateway's antispoof: the lab container lost queries the gateway and the Pi container answered, and failed its `cloudflare.com` healthcheck each time the record expired. The image's entrypoint (`files/entrypoint.sh`, run with `NET_ADMIN`) deletes every default route except `unbound_container_default_gateway` (`192.168.1.1` on lab, `10.89.1.1` on the Pi) and exits if that one is missing. Clients on each VLAN are still answered over that VLAN's connected route.

## VM provisioning flow

All KVM VMs (unifi, RHEL/OL, Ubuntu) are created by Terraform, but Terraform is never run by hand: Ansible drives it. The `virtualization`, `rhel-vms` and `ubuntu-vms` roles are tasks in the `hosts: lab` play, so every step below executes **on the lab server**, not on the controller.

1. **Ansible prepares the inputs on lab.** The role creates `/var/lab/terraform/<set>/`, downloads base images into `/var/lib/libvirt/images/`, and templates `main.tf` plus per-VM cloud-init `user-data` / `network-config` into that directory. SSH keys for the VMs come from lab's own `~/.ssh/id_ed25519.pub` and the user's `authorized_keys`.
2. **Ansible runs Terraform on lab.** `terraform init -upgrade` and `terraform apply -auto-approve` run as `ansible.builtin.command` tasks (as `ansible_user`). The task reports "changed" unless the output contains `No changes.`
3. **Terraform creates the VMs through local libvirt.** The provider uses `uri = "qemu:///system"`, the local libvirt socket, which is why Terraform must run on the libvirt host. It creates the base and overlay volumes, the cloud-init ISO and the domain. State stays on lab in `/var/lab/terraform/{unifi,rhel,ubuntu}/`.
4. **Cloud-init does first boot.** It sets the static IP, user and SSH keys inside each guest.
5. **Ansible waits for the guests.** If the apply changed anything, the role waits for port 22, then SSHes from lab into each VM and runs `cloud-init status --wait`.
6. **Separate plays configure the guests.** Later plays in `lab.yml` connect directly from the controller to each VM: `unifi`, `rhel-setup`, `ol-setup`, `ubuntu-setup`, plus `node-exporter`.

The `virtualization` role runs first in the lab play. It installs libvirt and Terraform (from the HashiCorp repo) and generates lab's SSH key, which `rhel-vms` and `ubuntu-vms` depend on. This differs from the switch: `terraform/switch/` is plain Terraform that you run from the controller.

## RHEL/OL VMs

The `rhel-vms` role runs on the lab server and uses Terraform (`dmacvicar/libvirt` provider v0.7.6) to provision KVM VMs via libvirt. Terraform state lives at `/var/lab/terraform/rhel/`. VM definitions are in `roles/rhel-vms/defaults/main.yml`.

Key implementation details:
- RHEL 9+ requires x86-64-v2 CPU — all VMs use `cpu { mode = "host-passthrough" }`
- Cloud-init ISOs use `lifecycle { ignore_changes = all }` to work around a libvirt provider bug with running VMs
- OL9 image is downloaded automatically via `get_url` (public URL, no auth required); RHEL images must be downloaded manually
- Disk overlays use per-VM `disk_size` (currently 48 GiB / 51539607552 bytes for all VMs)

**RHEL VMs** (`roles/rhel-setup`): Bootstrap uses `raw` module to register RHSM subscription (with `no_log: true`, since the command interpolates `rhsm_username`/`rhsm_password`) and install `python39` + `python3-dnf` before facts can be gathered. Also installs and registers `insights-client` with an hourly systemd timer. RHEL 8 requires `ansible_python_interpreter: /usr/bin/python3.9` (set in `group_vars/rhel/vars.yml`).

**OL9 VM** (`roles/ol-setup`): Oracle Linux ships with Python 3, so no bootstrap needed. No subscription required.

## Ubuntu VMs

The `ubuntu-vms` role mirrors `rhel-vms` for Ubuntu test VMs (currently `bionic`, 18.04, and `focal`, 20.04): same Terraform layout, state at `/var/lab/terraform/ubuntu/`, VM definitions in `roles/ubuntu-vms/defaults/main.yml`. Cloud images are downloaded from `cloud-images.ubuntu.com` via `get_url`. VMs get their IP from a gateway DHCP reservation and a DNS name from the matching `management` record in `unbound_views` (`group_vars/all/vars.yml`); they are in the `ubuntu` inventory group.

**Ubuntu VMs** (`roles/ubuntu-setup`): Disables all automatic updates, re-applied on every run — zeroes the `APT::Periodic` settings in `/etc/apt/apt.conf.d/20auto-upgrades`, masks `apt-daily{,-upgrade}.{timer,service}` and `unattended-upgrades.service`, and holds snap auto-refresh indefinitely (`snap refresh --hold`). Every task uses `raw`, since bionic's Python 3.6 and focal's 3.8 are too old for the controller's ansible-core; the play runs with `gather_facts: false`.

Both roles render cloud-init from the shared playbook-level `templates/vm-user-data.yml.j2` and `templates/vm-network-config.yml.j2` (Ansible falls back to the playbook `templates/` dir when a role has no local copy). Each role sets `vm_admin_group` on its template task — `wheel` for RHEL/OL, `sudo` for Ubuntu.

## VM (unifi)

The `virtualization` role runs on the lab server and uses Terraform (`dmacvicar/libvirt` provider v0.7.6) to provision a KVM VM via libvirt. Terraform state lives at `/var/lab/terraform/unifi/`. Cloud-init handles static IP config (netplan, interface `enp0s3`), user creation, and SSH key injection. The lab server's own SSH key (`~/.ssh/id_ed25519`) is generated by the role and injected into the VM so Ansible can poll `cloud-init status --wait` after provisioning.

The `unifi` role then runs against the VM directly to install UniFi OS Server. Its TLS certificate is the lab wildcard, fetched by `acme-client` (see ACME certificate).

## Jellyfin

The `jellyfin` role runs on the lab server. `jellyfin-nginx` (TLS termination) has a macvlan IP on `marisol0` (`jellyfin_ip`, 10.47.2.6) plus a private `jellyfin-internal` bridge network (172.16.1.0/24); the `jellyfin` container itself only sits on `jellyfin-internal` (172.16.1.2) and is reached via nginx's `proxy_pass`. The `podman` role puts the `jellyfin-br0` bridge interface in its own firewalld zone (`containers`) with a `containers-to-inet` policy so the bridge's containers get masqueraded internet access.

`jellyfin-internal` is IPv4-only — no AAAA/IPv6 route. Because metadata providers (TMDb, OMDb, etc.) are dual-stack, the jellyfin container needs `DOTNET_SYSTEM_NET_DISABLEIPV6=1` set; otherwise .NET's Happy Eyeballs connection logic races the unreachable IPv6 address and metadata lookups fail with `SocketException: Resource temporarily unavailable` instead of falling back to the working IPv4 path.

The media library is NFS-mounted from the NAS (`nfs-media` role) and bind-mounted into the container at `/media`. The shares are **systemd automounts** (`x-systemd.automount`, `_netdev,nofail`): nothing mounts at boot, the first access triggers the mount, and a failed attempt errors after `nfs_mount_timeout` (30s, `x-systemd.mount-timeout`), so an unreachable NAS can't block boot or the host. Soft mounts with `timeo=50,retrans=3` make I/O on an established mount fail after a few seconds rather than hang.

The mounts use the NAS **IP**, not its hostname: marisol-view DNS is served by pihole/unbound containers on this same host, which start after the mounts are first attempted at boot, so a hostname source can fail to resolve. The jellyfin bind mount of `/media` uses `propagation: rslave`; with the default private propagation the container never sees an NFS mount made on top of the autofs after it started (it gets an empty directory and "Operation not permitted"). `jellyfin.service` is ordered `After=remote-fs.target` so the automount points exist when the container is created. Symptom of a broken mount: jellyfin healthy, libraries empty, `Could not find file '/media/...'` errors; check `findmnt /media/movies` and `systemctl status media-movies.automount` on lab.

`x-systemd.mount-timeout` only takes effect on `/etc/fstab` entries (via the fstab generator), not on transient units made with `systemd-mount`.

Each compose stack in `/var/lab/compose/` (pihole, unbound, monitoring, jellyfin) sets its own top-level `name:`, so each gets its own podman project and pod (`pod_<name>`). Without it podman-compose falls back to the directory basename, so every stack became project `compose` / `pod_compose`: at boot they raced to create the shared pod (`no pod with name or ID pod_compose found`), and one stack's `down` could remove another's freshly created containers. All volumes and networks are explicitly named or `external`, so the project name doesn't change any data or network names.

## ACME certificate

The `acme` role (lab only) uses lego in a container to issue one Let's Encrypt certificate for `lab_domain` and `*.lab_domain` (`home.westbathdigital.com`) with DNS-01 challenges against Cloudflare. `acme-renew.timer` runs `/usr/local/sbin/acme-renew` daily; lego v5's `run` renews only when due. The script then runs `acme-deploy`, which copies the certificate and key to every entry in `acme_targets` (`group_vars/lab/vars.yml`) whose files differ, and restarts that entry's systemd unit. The service roles (monitoring, jellyfin, pihole) ship no certificates of their own; they mount the files ACME writes, so `acme` runs before them in `lab.yml`.

- Propagation checks use `1.1.1.1`, because the lab resolvers serve `lab_domain` as a static local zone and never see the challenge TXT records.
- `acme_staging` (default true) selects the Let's Encrypt staging server. Staging and production keep separate data directories under `/var/lab/acme`, so switching triggers a fresh issuance.
- The Cloudflare token can edit every record in the zone (Cloudflare can't scope it more narrowly), so only lab holds it.

**Other hosts (pihole2, unifi).** Other hosts use the same wildcard certificate. A separate certificate per host would put each hostname in the public Certificate Transparency logs, and on this internal network the shared key was judged not worth that. With `acme_export: true`, `acme-deploy` also writes the bundle to `/var/lab/acme-export/lab.pem` (chain then key, `root:acme-sync` 0640).

Each host pulls the bundle; lab never connects out, and the Cloudflare token stays on lab:

- The `acme-client` role generates an SSH key on the host (`/etc/acme-client/id_ed25519`).
- It adds that key to the `acme-sync` account on lab with `restrict,command="cat /var/lab/acme-export/lab.pem"`, so the key can read that one file and nothing else.
- It pins lab's SSH host key, read from lab itself.
- `acme-fetch.timer` (03:00 daily, after lab's renewal check) runs `/usr/local/sbin/acme-fetch`. The script rejects a bundle with a missing part, an expired certificate, or a key that doesn't match. It then deploys to that host's `acme_targets` in the same format as on lab.

Run `lab.yml --tags acme` (which creates the account and export) before a host's `acme-client` role. Targets are in `group_vars/pi/vars.yml` and `group_vars/unifi/vars.yml`. On a client a target may set `hook` instead of (or as well as) `unit`: a command run once after its files change. unifi uses `/usr/local/sbin/unifi-install-cert` (from the `unifi` role), which `podman cp`s the certificate into the rootless `uosserver` container and restarts it. It overwrites the files of the certificate UniFi OS actually serves: the one named by `activeCertId` in `/data/unifi-core/config/settings.yaml` (a certificate uploaded in the UI), or the built-in `unifi-core.crt` if none is active. UniFi regenerates `unifi-core.crt` at startup, so writing only that file has no effect while an uploaded certificate is active.

## Monitoring

The `monitoring` role runs Grafana (192.168.1.7) and Prometheus (192.168.1.8) as containers on the lab host. The `node-exporter` role deploys the Prometheus node exporter on all managed Linux hosts (lab, unifi, rhel8, rhel9, ol9, bionic, focal). bionic and focal use a raw-only install path (`node_exporter_use_raw`, set in `group_vars/ubuntu`) because their Python is too old for ansible-core modules. The gateway (OpenBSD, `gateway.yml`) installs the `node_exporter` package instead and runs it from its rc.d script, listening only on `192.168.1.1:9100`; pf already blocks the other VLANs from reaching the management network.

**Bandwidth.** The "Network – Bandwidth" dashboard reads the gateway's interface counters. `igc0` is the fiber link. Each VLAN's counters come from the gateway's side: it *transmits* what a VLAN downloads and *receives* what it uploads. `aggr0` carries VLAN 1 untagged plus the tagged `vlan2`–`vlan4`, so VLAN 1 alone is `aggr0` minus those three. That covers traffic through the gateway only (internet, the gateway's own DNS/DHCP, and what pf allows between VLANs). Traffic between hosts on the same VLAN is switched and never reaches the gateway, so it isn't shown.

The monitoring stack also runs `jellyfin-exporter`: a small stdlib-only Python script (`roles/monitoring/files/jellyfin_exporter.py`) in a `python:3-alpine` container. It queries the Jellyfin API through nginx at `http://jellyfin.home.westbathdigital.com` (by name: a bare-IP request misses nginx's `server_name` and 404s) with `jellyfin_api_key`. For each movie and TV library it exports `jellyfin_library_items{library,type}` and `jellyfin_library_runtime_seconds{library,type}`, caching results for 5 minutes. Both exporters (`pihole-exporter`, `jellyfin-exporter`) sit only on the `monitoring-internal` bridge (172.16.2.0/24), which Prometheus also joins; Prometheus scrapes them by container name, and their outbound traffic is NATed through the host. **Pihole queries.** `pihole-query-exporter` (`roles/monitoring/files/pihole_query_exporter.py`, same `python:3-alpine` pattern) polls `/api/queries` on all six pihole instances every 15s and counts each query once: `pihole_dns_queries_total{server,vlan,client,client_name,host,domain,result}`. `host` is the name queried. `domain` is its registrable domain (a heuristic, not the Public Suffix List), and names under `lab_domain` group as `lab_domain`. `result` is one of forwarded, cached, blocked or other. Every VLAN is served by a lab/pi pair, so the "Pi-hole – Queries" dashboard sums over `server` by default. It starts counting from the moment it starts (no backfill), ignores the containers' own 127.0.0.1 healthchecks, and drops series idle for 24h (`SERIES_TTL`). It reaches lab's piholes on `pihole-api` and pihole2's on their VLAN IPs, NATed out of `monitoring-internal`. Both web passwords (`pihole_password` from the lab and pi vaults) are passed in its environment. `pihole_query_exporter_up` shows which instances it can poll. The older `pihole-exporter` containers (ekofr, management instances only) still provide the summary metrics.

Dashboards in `roles/monitoring/files/dashboards/` are file-provisioned into Grafana and read-only in the UI. To change one, edit the JSON in the repo.

## Gateway

The `gateway-network` role syncs `/etc/hostname.*` files from `roles/gateway-network/files/` and reboots if anything changed. `become_method` is `doas` (not sudo) for the gateway — set in `group_vars/gateway/vars.yml`.

**WireGuard.** `wireguard_tunnels` (`group_vars/gateway/vars.yml`) defines remote-access tunnels, each treated like the VLAN it reaches: `wg0` → management (10.47.11.0/24, UDP 51820), `wg1` → marisol (10.47.12.0/24, UDP 51821). The role templates `/etc/hostname.wgN` (private keys from `group_vars/gateway/vault.yml`) and, when one changes, destroys and re-creates just the tunnels with `netstart` instead of rebooting. `pf.conf` passes the WireGuard ports in on `egress` and adds the tunnel subnets to the cross-network blocks; its `$wg_*_net` macros must match the tunnel addresses. Peers are listed per tunnel (one /32 each). The guest peer `glasscpp` (10.47.12.4) is further limited by `pf.conf` to VLAN 2 without the NAS. Clients use the matching VLAN pihole for DNS; the piholes run with `dns.listeningMode: all` so they answer the tunnel subnets.

**DDNS.** The `ddns` role owns the public `vpn.westbathdigital.com` A record (DNS only, TTL 300) that the WireGuard clients connect to; it is deliberately not in `terraform/dns`. `/usr/local/sbin/ddns`, run from root's crontab every 5 minutes, reads the `egress` IPv4 address, compares it with the record through the Cloudflare API, and creates or updates the record only when the address, TTL or proxy setting differ. Changes and errors are logged to syslog with tag `ddns` (`grep ddns /var/log/daemon`). The token (`vault_cloudflare_ddns_api_token`) is created in `terraform/dns` and sits in `/etc/ddns.headers` (0600) so it never appears in a process list.

## Switch

`nas` (TrueNAS Scale, 192.168.1.4) is not automated at all. The switch, however, is
partially automated: `terraform/switch/` manages it directly (VLANs, interface
descriptions, LAG membership, system/NTP/syslog settings, management SVI) via the
`CiscoDevNet/iosxe` Terraform provider over NETCONF/RESTCONF — it isn't run from an
Ansible playbook. See `terraform/switch/README.md` for what's managed, what IOS-XE
16.12/provider limitations force to stay manual (switchport mode, PoE, DNS servers),
and how to run `terraform apply` against it.
