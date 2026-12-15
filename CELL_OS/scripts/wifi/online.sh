#!/bin/bash
# Apply after the cold HDD test over Jupiter with the cable unplugged.
set -euo pipefail
export LC_ALL=C
[[ $EUID = 0 && $(uname -r) = 6.18.67-cell-ai-wifi ]] || exit 1
[[ $(findmnt -no SOURCE /) = /dev/cellr1 && $(cat /sys/class/net/eth0/carrier) = 0 ]] || exit 1
read -r _ _ local_ip _ <<< "${SSH_CONNECTION:?preserve SSH_CONNECTION via sudo}"
iface=$(ip -4 -o addr show scope global | awk -v ip="$local_ip" 'index($4, ip"/")==1 {print $2}')
[[ $iface =~ ^(en|wl)[a-zA-Z0-9]+$ && $(readlink -f "/sys/class/net/$iface/device/driver") = */ps3_jupiter_sta ]] || exit 1
networkctl status "$iface" --no-pager | grep -F 'Network File: /etc/systemd/network/15-cell-jupiter.network'
networkctl status eth0 --no-pager | grep -F 'Network File: /etc/systemd/network/20-wired.network'
wpa_cli -i "$iface" status | grep '^wpa_state=COMPLETED$'
waiter=/usr/lib/systemd/systemd-networkd-wait-online
"$waiter" -i eth0 -i "$iface" --any --timeout=5

# Exclude absent Ethernet from the aggregate state consumed by timesyncd.
# Explicitly accept either interface if a unit requests network-online.target.
wired=/etc/systemd/network/20-wired.network.d/90-cell-optional.conf
unit=/etc/systemd/system/systemd-networkd-wait-online.service.d/90-cell-any.conf
link_conf=$'[Link]\nRequiredForOnline=no'
wait_conf=$'[Service]\nExecStart=\nExecStart='"$waiter -i eth0 -i $iface --any"
for path in "$wired" "$unit"; do
    [[ ! -L $path && ( ! -e $path || -f $path ) ]] || exit 1
done
[[ ! -e $wired || $(cat "$wired") = "$link_conf" ]] || exit 1
[[ ! -e $unit || $(cat "$unit") = "$wait_conf" ]] || exit 1
if [[ ! -e $unit ]]; then
    printf '%s\n' "$wait_conf" | install -Dm644 /dev/stdin "$unit"
    systemctl daemon-reload
fi
if [[ ! -e $wired ]]; then
    printf '%s\n' "$link_conf" | install -Dm644 /dev/stdin "$wired"
    networkctl reload
fi
systemctl show systemd-networkd-wait-online.service -p ExecStart | grep -F -- "-i eth0 -i $iface --any"
systemctl is-active ssh systemd-timesyncd "cell-wifi@$iface.service"
timedatectl timesync-status
