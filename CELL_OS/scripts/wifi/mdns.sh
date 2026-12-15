#!/bin/bash
# Enable Bonjour on Jupiter, or extend an existing CELL setup to Ethernet.
set -euo pipefail
export LC_ALL=C
[[ $EUID = 0 && $(uname -r) = 6.18.67-cell-ai-wifi ]] || exit 1
[[ $(findmnt -no SOURCE /) = /dev/cellr1 ]] || exit 1
global=/etc/systemd/resolved.conf.d/90-cell-mdns.conf
global_conf=$'[Resolve]\nMulticastDNS=yes'
link_conf=$'[Network]\nMulticastDNS=yes'
if [[ $# = 1 && $1 = --wired ]]; then
    [[ $(hostname -s) = cell-ai && $(cat /etc/hostname) = cell-ai ]]
    [[ -f $global && ! -L $global && $(cat "$global") = "$global_conf" ]]
    networkctl status eth0 --no-pager | grep -E '^[[:space:]]*Network File: /etc/systemd/network/20-wired\.network$'
    wired=/etc/systemd/network/20-wired.network.d/90-cell-mdns.conf
    [[ ! -L ${wired%/*} && ! -L $wired ]]
    if [[ -e $wired ]]; then
        [[ -f $wired && $(cat "$wired") = "$link_conf" ]]
    else
        printf '%s\n' "$link_conf" | install -Dm644 /dev/stdin "$wired"
    fi
    # Apply just this setting on the live link, leaving the DHCP lease alone.
    resolvectl mdns eth0 yes
    resolvectl status eth0 | grep -F '+mDNS'
    systemctl is-active ssh systemd-resolved systemd-networkd
    exit 0
fi
[[ $# = 0 ]] || exit 2
[[ $(readlink -f /sys/class/net/enu2i4/device/driver) = */ps3_jupiter_sta ]] || exit 1
networkctl status enu2i4 --no-pager | grep -F 'Network File: /etc/systemd/network/15-cell-jupiter.network'
wpa_cli -i enu2i4 status | grep '^wpa_state=COMPLETED$'
[[ -f /etc/hosts && ! -L /etc/hosts && -f /etc/hostname && ! -L /etc/hostname ]] || exit 1
[[ $(cat /etc/hostname) =~ ^cell-ai(-01)?$ ]] || exit 1
grep -Eq '^127\.0\.1\.1 cell-ai(-01| cell-ai-01)$' /etc/hosts
link=/etc/systemd/network/15-cell-jupiter.network.d/90-cell-mdns.conf
[[ ! -L $global && ! -L $link ]] || exit 1
[[ ! -e $global || $(cat "$global") = "$global_conf" ]] || exit 1
[[ ! -e $link || $(cat "$link") = "$link_conf" ]] || exit 1
sed -i 's/^127\.0\.1\.1 cell-ai-01$/127.0.1.1 cell-ai cell-ai-01/' /etc/hosts
hostnamectl --static --transient hostname cell-ai
[[ $(hostname -s) = cell-ai && $(cat /etc/hostname) = cell-ai ]]
printf '%s\n' "$global_conf" | install -Dm644 /dev/stdin "$global"
printf '%s\n' "$link_conf" | install -Dm644 /dev/stdin "$link"
systemctl reload systemd-resolved.service
resolvectl mdns enu2i4 yes
resolvectl status enu2i4 | grep -F '+mDNS'
systemctl is-active ssh systemd-resolved cell-wifi@enu2i4.service
