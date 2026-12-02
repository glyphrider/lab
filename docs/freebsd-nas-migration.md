# NAS: TrueNAS Scale → FreeBSD migration plan

_Status: proposed, 2026-12-02._

## Summary and scope

Replace TrueNAS Scale 25.04.2.6 on the NAS (192.168.1.4) with plain FreeBSD, configured by a new `nas.yml` playbook. The goal is to learn and tune the system directly, so the design uses the FreeBSD base system where it can, and Ansible installs whole, readable config files.

**Only the OS changes.** The `tank` and `scratch` pools are imported, not rebuilt. FreeBSD goes on a 500 GB SSD salvaged from `beast`, and the TrueNAS SSD stays untouched as the rollback. See [Boot disk](#boot-disk).

**Stays the same:** IP, MAC, VLANs 1 and 2, pool and dataset names, `/mnt/tank/...` paths, NFSv3. No client needs a config change.

**Out of scope:** encryption (nothing is encrypted today), alerting, pool layout changes, `zpool upgrade`, NFSv4, SMB, jails.

**Effort:** 10–16 hours hands-on, with 1–3 hours of NFS downtime at cutover (Phase 4), plus a short outage for the Phase 2 test. These are estimates.

**Done when:**

- [ ] FreeBSD boots unattended with both pools online and `zpool status` clean.
- [ ] All seven exports mount from `lab` and `stealth` at their current paths, with the same read/write access as today.
- [ ] Jellyfin plays from `/media/movies`, `/media/shows`, `/media/home-movies`, `/media/torrent-movies` and `/media/torrent-shows`.
- [ ] Snapshots, scrubs and SMART tests run on schedule.
- [ ] Prometheus scrapes the NAS, and the Grafana NAS dashboard shows pool state, disk health and capacity.
- [ ] `ansible-playbook nas.yml` reports no changes on a second run.
- [ ] The NAS comes back with no manual steps after a reboot.

## Current state

Read on 2026-12-02 from node_exporter, the export list and the repo, without logging in. "Unconfirmed" items are settled in Phase 1.

| Item | Value |
| --- | --- |
| Hardware | HP Z420, 64 GB RAM. Ran FreeBSD 12–13 and TrueNAS Core before Scale, so no hardware concerns |
| Boot disk | Kingston A400 240 GB SSD |
| `tank` | 3 × 12 TB Seagate, online, probably raidz1 (unconfirmed). About 8.1 TB used: 6.5 TB `torrent`, 1.6 TB everything else, excluding snapshots. 12.5 TB free |
| `scratch` | 1 × 6 TB Seagate, online, nearly empty at the top level |
| Network | One port (`eno1`, 1 Gbit/s): untagged VLAN 1, plus tagged `vlan2`. Switch port Gi1/0/4 |
| VLAN 1 address | 192.168.1.4 (the gateway has a DHCP reservation for it) |
| VLAN 2 address | 10.47.2.4, set statically on the NAS (not from DHCP) |
| NFS | v3 only since the last boot, 8 server threads, very few writes |
| SMB, iSCSI | Not answering on 192.168.1.4 |
| Leftovers | `tank/ix-applications` (k3s-era apps), `tank/.system` (TrueNAS internal) |
| Monitoring | node_exporter on 9100, but Prometheus doesn't scrape it |

**Exports, all open to `*`:**

| Export | Clients |
| --- | --- |
| `/mnt/tank/media/{movies,shows,home-movies}` | `lab` (VLAN 1, `nfs-media` role); `stealth` mounts movies and shows |
| `/mnt/tank/media/music` | Various internal clients on VLANs 1 and 2, including `stealth` |
| `/mnt/tank/archive` | `beast`, `stealth`, `nixie`, over VLANs 1 and 2; possibly other internal clients |
| `/mnt/tank/torrent/{movies,shows}` | `lab` reads; `beast` (192.168.1.21, VLAN 1) usually writes |

`nixie` is also a WireGuard peer on `wg1` (10.47.12.3). Over the tunnel it reaches the NAS on VLAN 2, but with a 10.47.12.0/24 source address.

## Target design

**Version:** FreeBSD 15.1, or the newest 15.x release at install time. 15.1 has OpenZFS 2.4.2, newer than the 2.3 in TrueNAS 25.04, and is supported until 2027-03-31. Its installer uses base-system packages (pkgbase) by default; updates follow `freebsd-base(7)`, with a `bectl` boot environment made first.

| Job | Implementation | Managed file |
| --- | --- | --- |
| Boot, services | base | `/etc/rc.conf`, `/boot/loader.conf`, `/etc/sysctl.conf` |
| Network, VLAN 2 | base | `/etc/rc.conf` |
| Firewall | `pf` (base) | `/etc/pf.conf` |
| Time | `ntpd` (base), from the gateway | `/etc/ntp.conf` |
| Dataset properties | `community.general.zfs` | `group_vars/nas/vars.yml` |
| NFS | `nfsd`, `mountd` (base) | `/etc/exports` |
| Scrubs, pool status | `periodic(8)` (base) | `/etc/periodic.conf` |
| Disk faults | `zfsd` (base) | `/etc/rc.conf` |
| SMART tests | `smartmontools` (pkg) | `/usr/local/etc/smartd.conf` |
| Snapshots | `sanoid` (pkg) | `/usr/local/etc/sanoid/sanoid.conf` |
| Metrics | `node_exporter` (pkg) plus a textfile script | `/usr/local/libexec/nas-metrics` |
| Dashboard | Grafana, on `lab` | `roles/monitoring/files/dashboards/nas.json` |

**Rules:**

- **Ansible never creates or destroys pools.** `community.general.zfs` creates a missing dataset, so `nas-zfs` first checks that both pools are imported and fails if they aren't.
- **`sharenfs` stays off.** `/etc/exports` is the only place exports are defined.
- **One owner per file.** `rc.conf` is a whole-file template, so don't mix in `sysrc`.
- **Tune by measurement.** Start ARC and NFS at defaults; change one setting at a time and compare in Prometheus. At 1 Gbit/s, the network is the likely limit for large sequential reads.

### Network and firewall

The interface name (probably `em0`) comes from Phase 2 and goes in `nas_nic`:

```sh
# /etc/rc.conf (excerpt)
ifconfig_em0="inet 192.168.1.4/24"
vlans_em0="2"
ifconfig_em0_2="inet 10.47.2.4/24"
defaultrouter="192.168.1.1"
static_routes="wg1"
route_wg1="-net 10.47.12.0/24 10.47.2.1"
gateway_enable="NO"
```

Both addresses are static. The `wg1` route sends replies to WireGuard clients back out VLAN 2. Without it they'd leave through the VLAN 1 default route, an asymmetric path through the gateway's firewall.

Use addresses, never hostnames: marisol DNS runs on `lab`, which depends on this NAS. Keep the VLAN limits: the NAS has no address on VLANs 3–5, and `trunk allowed vlan 1,2` on Gi1/0/4 stays in place ([switch README](../terraform/switch/README.md)).

`pf.conf` blocks inbound by default and passes SSH and 9100 from management, NFS from the export networks, and ICMP. The gateway's `pf.conf` is OpenBSD's dialect, so don't copy it unchanged. NFSv3 helpers use random ports by default, so `rc.conf` pins them:

| Service | Port |
| --- | --- |
| rpcbind | 111 |
| nfsd | 2049 |
| mountd | 892 |
| statd | 662 |
| lockd | 32803 |

### NFS

```sh
# /etc/rc.conf (excerpt)
nfs_server_enable="YES"
nfsv4_server_enable="NO"
mountd_enable="YES"
mountd_flags="-r -p 892"
rpcbind_enable="YES"
rpc_statd_enable="YES"
rpc_statd_flags="-p 662"
rpc_lockd_enable="YES"
rpc_lockd_flags="-p 32803"
```

```
# /etc/exports (shape only: add maproot/mapall and -ro from the Phase 1 inventory)

# movies; shows and home-movies follow the same pattern
/mnt/tank/media/movies -network 192.168.1.0/24
/mnt/tank/media/movies -network 10.47.2.0/24

# music and archive: VLANs 1 and 2, plus wg1 for nixie
/mnt/tank/archive -network 192.168.1.0/24
/mnt/tank/archive -network 10.47.2.0/24
/mnt/tank/archive -network 10.47.12.0/24

# torrent: VLAN 1 only. lab reads, beast writes
/mnt/tank/torrent/movies -ro 192.168.1.3 192.168.1.10
/mnt/tank/torrent/movies 192.168.1.21
```

- `lab` has two management addresses (.3 and the `mgmt0-shim` .10). Check which one NFS uses and drop the other.
- Each dataset is its own filesystem, so each needs its own lines.
- Reproduce TrueNAS's `maproot`/`mapall` and read-only settings. The numeric UIDs and GIDs must match the files on disk.
- Export only to VLANs 1 and 2 and `wg1`, and only where a client needs it. This is stricter than today's `*`.
- Since 15.0 the server requires clients to use privileged source ports. Linux does by default. If something breaks, `nfs_reserved_port_only="NO"` restores the old behavior.

### Boot disk

Use the 500 GB SATA SSD from `beast`. Rolling back is then a disk swap, and the TrueNAS install is never written to. The 1 TB SSD stays in `beast`; `zroot` doesn't need the space, and it can become a mirror later (`zpool attach`).

Installing erases the SSD. Before pulling it, check that nothing on `beast` mounts or boots from it, copy off anything worth keeping, and check its SMART health and wear.

### Snapshots and health

`sanoid` snapshots `archive`, `home` and `media` and skips `torrent`. Retention matches TrueNAS's current schedule (Phase 1). It leaves TrueNAS's existing snapshots alone; prune those by hand after acceptance.

```sh
# /etc/periodic.conf
daily_status_zfs_enable="YES"
daily_scrub_zfs_enable="YES"
daily_scrub_zfs_default_threshold="35"   # days between scrubs
```

### Monitoring

A Grafana dashboard replaces the TrueNAS one. Alerting is out of scope, so a failed disk shows up only when someone looks. Daily `periodic` output and `smartd` messages go to local root mail.

| Dashboard row | Panels | Source |
| --- | --- | --- |
| Disks (top) | Per-disk ZFS state and read/write/checksum errors; SMART status, temperature, reallocated and pending sectors, power-on hours | `nas-metrics` |
| Pools | `tank` and `scratch` state, last scrub time and errors, resilver progress | `nas-metrics` |
| Capacity | Used and free per pool, used per dataset (including snapshots), growth over time | `nas-metrics` |
| System | CPU, memory, ARC size and hit rate, network throughput, uptime | node_exporter, with ARC also from `nas-metrics` if its ZFS collector fails |

- **`nas-metrics`** is a cron script that writes node_exporter textfile metrics every 5 minutes, from `zpool status -j`, `zpool list`, `zfs list` and `smartctl -j`. node_exporter's own ZFS collector doesn't appear to expose pool state on FreeBSD. If that collector errors on 15.x, turn it off with `--no-collector.zfs`.
- **Failed disks:** per-disk state comes from `zpool status`, so a dead or missing disk still appears when `smartctl` can't read it.
- **Stale data:** show the age of the metrics file, so a dead script doesn't look like a healthy NAS.
- **Provisioning:** the dashboard JSON joins the two in `roles/monitoring/files/dashboards/`.

## Repo changes

```
nas.yml                         # hosts: nas
inventory.ini                   # + [nas] nas ansible_host=192.168.1.4
group_vars/nas/vars.yml         # doas, python path, nas_nic, exports, dataset properties
roles/nas-setup/                # bootstrap, packages, users, sshd, ntpd, loader/sysctl
roles/nas-network/              # rc.conf, pf.conf
roles/nas-zfs/                  # pool check, dataset properties, sanoid
roles/nas-nfs/                  # exports, mountd reload
roles/nas-health/               # periodic, zfsd, smartd, nas-metrics
roles/node-exporter/            # + tasks/freebsd.yml, FreeBSD handler
roles/monitoring/               # + node_nas scrape job, nas.json dashboard
```

- **Bootstrap:** FreeBSD has no Python or doas at first. `nas-setup` starts with `gather_facts: false` and a `raw` task run as root that installs `python3` and `doas`. The play then uses `ansible_user: ansible`, `ansible_become_method: doas` (as on the gateway) and `ansible_python_interpreter: /usr/local/bin/python3`.
- **Modules:** `pkgng`, `zfs`, `zfs_facts`, `sysctl` and the `doas` become plugin are already in the Nix dev shell.
- **node-exporter:** `main.yml` gets a FreeBSD branch that installs the package and enables the service. The current handler is systemd-only, so this branch needs its own.
- **pf lockout protection:** validate with `pfctl -nf` before installing, and keep a console attached for the first load.
- **Certificates:** none needed, since the web UI goes away. `acme-client` doesn't apply.

| Role | Hours |
| --- | --- |
| `nas-setup`, playbook, inventory | 1–2 |
| `nas-network`, `nas-zfs`, `nas-nfs` | 3–4 |
| `nas-health`, snapshots | 1–2 |
| `node-exporter`, `monitoring` (with the dashboard), docs | 2–3 |

The rest of the 10–16 hours is Phases 1, 2 and 4.

## Phases

Phase 1 happens on live TrueNAS. Phase 2 takes the NAS down briefly. Phase 3 touches nothing real. Phase 4 is the cutover.

### 1. Inventory and back up (TrueNAS running)

- [ ] Save the TrueNAS config (System → General → Manage Configuration), including the secret seed.
- [ ] Record the output of:

    ```sh
    zpool status -v
    zpool get all tank scratch
    zfs get -r -t filesystem,volume acltype,aclmode,mountpoint,canmount,xattr,quota,reservation tank scratch
    zfs list -t snapshot -o name,used,creation
    cat /etc/exports
    ip addr; ip route
    getent passwd; getent group
    ```

- [ ] Record the snapshot, scrub, SMART, replication and cron tasks from the UI.
- [ ] Confirm nothing needed runs as an app, VM or container, and that SMB isn't used on VLAN 2.
- [ ] Check that nixie reaches its shares over WireGuard today.
- [ ] Find every NFS client: `showmount -a 192.168.1.4` (may be stale), plus `ss -tn sport = :2049` on the NAS over a few days.
- [ ] Run a scrub on `tank` and finish with zero errors.
- [ ] Copy irreplaceable data off the machine. `home-movies` (11 GB) and `archive` (about 240 GB) fit on one USB disk. Open some files from the copy.
- [ ] Optional: `zfs send` the 1.6 TB of non-torrent data to `scratch`. That guards against mistakes on `tank`, not against losing the machine.
- [ ] Salvage the 500 GB SSD from `beast`, after the checks in [Boot disk](#boot-disk).

**Exit:** inventory saved, off-machine copy readable, scrub clean.

### 2. Test the pool from a live USB (short outage)

Pause writers first. Don't export `tank` from TrueNAS: it holds `tank/.system`, and exporting in the UI can remove share settings. Shut TrueNAS down cleanly, boot FreeBSD and run:

```sh
zpool import                                  # lists pools and any unsupported features
zpool import -f -o readonly=on -R /mnt tank
zpool status tank
zpool get all tank | grep feature@            # compare with: zpool upgrade -v
zfs get -r -t filesystem acltype tank
getfacl /mnt/tank/media/movies                # check a few files per dataset
ifconfig -l; dmesg | grep -i ether            # interface name for nas_nic
zpool export tank
```

A read-only import can succeed where a read-write one can't, so **the feature comparison is the real test.** Every `active` feature must appear in FreeBSD's `zpool upgrade -v`. Repeat for `scratch`. Then boot TrueNAS again and check its shares.

**Exit:** all active features supported, interface name recorded, permissions readable, TrueNAS back to normal.

### 3. Build the roles in a VM (no outage)

Use a FreeBSD VM of the same release. 192.168.1.32 is already reserved for `freebsd`.

- [ ] Give it spare virtual disks with test pools named `tank` and `scratch` and the same dataset layout.
- [ ] Write the roles, overriding the NIC, addresses and disk list for the VM.
- [ ] Mount every export from a Linux client over NFSv3, with pf on. Test read, write, locking and UID mapping.
- [ ] Pull a virtual disk: the dashboard should show the disk and pool as failed.
- [ ] Reboot the VM; everything comes back.

**Exit:** a fresh install plus `nas.yml` reaches the Done list on the VM; the second run reports no changes.

### 4. Cutover (1–3 hours)

1. Stop writers and Jellyfin. Unmount the shares on `lab` and `stealth`.
2. Take a recursive snapshot: `zfs snapshot -r tank@pre-freebsd`. This is the last TrueNAS state.
3. Shut down. Remove the TrueNAS SSD, label it and keep it. **Unplug the data disks** so the installer can't touch them.
4. Fit the 500 GB SSD and install FreeBSD on it: root on ZFS, pool name `zroot`, sshd on, static 192.168.1.4. Create the `ansible` user with your key.
5. Shut down, reconnect the data disks and boot.
6. Import without `-R`, so the pools are remembered at boot. `-N` stops them mounting before the paths are set:

    ```sh
    zpool import -f -N tank
    zpool import -f -N scratch
    zfs set mountpoint=/mnt/tank tank
    zfs set mountpoint=/mnt/scratch scratch
    zfs get -r mountpoint,canmount,mounted tank scratch   # check before mounting
    zfs mount -a
    ```

    TrueNAS mounts pools under an alternate root, so the stored mountpoint is probably `/tank`. Compare with Phase 1 first. `tank/.system` and `tank/ix-applications` should stay unmounted: set `canmount=noauto` on any that mount.
7. Run the bootstrap, then `ansible-playbook nas.yml`.
8. Run `ansible-playbook lab.yml --tags monitoring`.
9. Remount on the clients. File handles change, so old mounts go stale.

**Exit:** every item in Done when.

### 5. Verify, then accept

- [ ] Compare `zfs list` usage and file counts with the Phase 1 record.
- [ ] Check write access as each real client user.
- [ ] Mount `archive` from nixie, at home and over WireGuard.
- [ ] Reboot the NAS with clients mounted, then reboot `lab`.
- [ ] Scrub `tank`.
- [ ] Run for two weeks before accepting.

### 6. Clean up (after acceptance)

- [ ] Update `CLAUDE.md`, `README.md`, `docs/architecture.md`, the Gi1/0/4 description and the TrueNAS notes in `terraform/switch/`.
- [ ] Destroy `tank/ix-applications` and `tank/.system` by hand, after checking what's in them.
- [ ] Destroy TrueNAS-era snapshots by hand, including `tank@pre-freebsd`.
- [ ] Wipe the TrueNAS SSD.
- [ ] Only now consider `zpool upgrade`. **It ends the option to roll back.**

## Rollback

Available until `zpool upgrade` or until any newer feature is activated. New files written under FreeBSD are kept.

1. On FreeBSD: `zfs inherit mountpoint tank` and the same for `scratch`, or restore the Phase 1 values if they were set locally. Otherwise TrueNAS mounts the pool at `/mnt/mnt/tank`. Undo any `canmount` changes too.
2. `zpool export tank scratch`, shut down, swap the SSDs.
3. Boot TrueNAS, check that both pools imported and the shares are up, and remount the clients.

Rolling back to `tank@pre-freebsd` isn't part of this: it would discard everything written since.

## Risks and open questions

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Active pool feature unsupported | Can't import read-write | Feature comparison in Phase 2, before anything changes |
| Installer overwrites a data disk | Data loss | Data disks unplugged during install; off-machine copy |
| Accidental `zpool upgrade` | No rollback | `zpool status` will suggest it. Ignore until Phase 6 |
| POSIX ACLs don't carry over | Wrong permissions | Check `acltype` and real files in Phase 2; use plain modes or convert. NFSv4 ACLs from the Core days are supported natively |
| UID/GID or `maproot` mismatch | Clients can't write | Copy numeric values from Phase 1; test writes in Phase 5 |
| Unknown NFS client loses access | Share breaks | Client survey in Phase 1; stricter exports are easy to widen |
| nixie can't mount over WireGuard | Remote access to archive breaks | `wg1` route, export and pf rule; test from outside in Phase 5 |
| pf or VLAN mistake cuts SSH | No remote access | Monitor and keyboard attached through Phase 5 |
| Broken OS update | Won't boot | `bectl` boot environment before each update |

**Open questions:**

- [ ] Does anything besides `beast` write to `torrent`? "Usually" suggests there may be.
- [ ] Which clients write to `archive` and `music`, and as which UIDs?
- [ ] `sanoid`, or a short script run by cron? This plan assumes `sanoid`, because home-grown pruning is an easy way to delete the wrong snapshots.

## References

- [FreeBSD 15.1 release notes](https://www.freebsd.org/releases/15.1R/relnotes/) (OpenZFS 2.4.2, pkgbase)
- [FreeBSD 15.0 release notes](https://www.freebsd.org/releases/15.0R/relnotes/) (NFS privileged ports)
- [FreeBSD supported releases](https://www.freebsd.org/security/)
- [TrueNAS 25.04 and OpenZFS 2.3](https://truenas.com/blog/fangtooth-openzfs-23)
- [node_exporter FreeBSD ZFS collector source](https://sources.debian.org/src/prometheus-node-exporter/1.9.1-1/collector/zfs_freebsd.go)
