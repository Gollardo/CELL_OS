#!/bin/bash
# Accept only SSID hex and a derived PSK on stdin through authenticated SSH.
set -euo pipefail
set +x
umask 077
ulimit -c 0
[[ $EUID = 0 && $(uname -r) = 6.18.67-cell-ai-wifi ]] || exit 1
ip -4 addr show dev eth0 | grep -q 'inet '
iface=
for path in /sys/class/net/*; do
    [[ $(readlink -f "$path/device/driver") = */ps3_jupiter_sta ]] || continue
    iface=${path##*/}
done
[[ $iface =~ ^(wl|en)[a-zA-Z0-9]+$ ]] || exit 1
IFS= read -r ssid
IFS= read -r psk
[[ $ssid =~ ^([0-9a-f]{2}){1,32}$ && $psk =~ ^[0-9a-f]{64}$ ]] || exit 1
cd "$(dirname "$0")"
install -d -m700 /etc/cell-wifi
if [[ -f /etc/cell-wifi/network.conf ]] &&
   [[ $(grep -c '^network={' /etc/cell-wifi/network.conf) -gt 1 ]]; then
    echo 'Several saved networks. Refusing to replace them with a single profile.' >&2
    exit 1
fi
tmp=$(mktemp /etc/cell-wifi/.network.XXXXXX)
trap 'rm -f -- "$tmp"' EXIT
printf 'ctrl_interface=/run/wpa_supplicant\nupdate_config=0\nnetwork={\n  ssid=%s\n  scan_ssid=1\n  proto=RSN\n  key_mgmt=WPA-PSK\n  pairwise=CCMP\n  psk=%s\n}\n' "$ssid" "$psk" > "$tmp"
unset ssid psk
mv "$tmp" /etc/cell-wifi/network.conf
trap - EXIT
install -m644 cell-wifi@.service /etc/systemd/system/
install -m644 15-cell-jupiter.network /etc/systemd/network/
install -m644 85-cell-jupiter.rules /etc/udev/rules.d/
systemctl daemon-reload
udevadm control --reload
networkctl reload
systemctl enable "cell-wifi@$iface.service"
systemctl restart "cell-wifi@$iface.service"
for i in {1..45}; do
    if wpa_cli -i "$iface" status 2>/dev/null | grep -qx 'wpa_state=COMPLETED' &&
       ip -4 -o addr show dev "$iface" scope global | grep -q 'inet '; then
        ip -br -4 addr show dev "$iface"
        exit 0
    fi
    sleep 1
done
echo 'WPA2 or DHCP still pending. Ethernet unchanged.' >&2
exit 1
