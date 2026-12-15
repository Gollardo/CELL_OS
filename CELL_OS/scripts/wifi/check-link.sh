#!/bin/bash
# From the Mac. Use the Ethernet host key for the console on its new address.
set -euo pipefail
cd "$(dirname "$0")/../.."
ip=${1:?pass the DHCP address reported for Jupiter}
[[ $ip =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ && $ip != 192.0.2.5 ]] || exit 1
opts=(-o BatchMode=yes -o ConnectTimeout=7 -o StrictHostKeyChecking=yes
      -o UserKnownHostsFile=build/region1/hdd-known-hosts -o HostKeyAlias=192.0.2.5 -o UpdateHostKeys=no)
route -n get "$ip" | grep -E 'interface: en0$'
for round in {1..5}; do
    ssh "${opts[@]}" "cell@$ip" 'bash -se' <<'CHECK'
set -eu
read -r client _ local_ip _ <<< "$SSH_CONNECTION"
iface=$(ip -4 -o addr show scope global | awk -v ip="$local_ip" 'index($4,ip"/")==1 {print $2}')
[[ $iface =~ ^(wl|en)[a-zA-Z0-9]+$ && $(readlink -f "/sys/class/net/$iface/device/driver") = */ps3_jupiter_sta ]] || exit 1
ip route get "$client" from "$local_ip" | grep "dev $iface "
ip route get 1.1.1.1 | grep "dev $iface "
sudo -n wpa_cli -i "$iface" status | grep -E '^(wpa_state|key_mgmt|pairwise_cipher)='
resolvectl query -i "$iface" deb.debian.org | head -2
getent ahostsv4 deb.debian.org >/dev/null
if command -v curl >/dev/null; then
    curl -fsSI --interface "$local_ip" --max-time 12 https://deb.debian.org/debian-ports/dists/sid/InRelease | head -1
else
    timeout 10 bash -c 'exec 3<>/dev/tcp/deb.debian.org/443'
fi
systemctl is-active ssh
CHECK
    if [[ $round -lt 5 ]]; then sleep 10; fi
done
