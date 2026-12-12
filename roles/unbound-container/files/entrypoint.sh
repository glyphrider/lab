#!/bin/sh
# The container joins one network per VLAN, and podman gives it a default
# route on each. Linux then moves outbound recursion between them, and a
# query leaving through the wrong VLAN gets dropped (on lab, by the gateway's
# antispoof). Keep only the default route via $DEFAULT_GW; clients on each
# VLAN are still answered over that VLAN's connected route.
set -e

if [ -n "$DEFAULT_GW" ]; then
	# BusyBox's `ip route show default` doesn't filter; select the lines here.
	ip route show | grep '^default ' | while read -r _ _ gw _; do
		[ "$gw" = "$DEFAULT_GW" ] || ip route del default via "$gw"
	done
	if ! ip route show | grep -q "^default via $DEFAULT_GW "; then
		echo "entrypoint: no default route via $DEFAULT_GW" >&2
		ip route show >&2
		exit 1
	fi
fi

exec "$@"
