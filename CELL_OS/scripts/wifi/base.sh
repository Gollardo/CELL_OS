#!/bin/bash
# Apply only after a working wireless SSH session. No RTC, SSH, boot or disk edits.
set -euo pipefail
export LC_ALL=C.UTF-8
[[ $EUID = 0 && $(uname -r) = 6.18.67-cell-ai-wifi ]] || exit 1
[[ $(findmnt -no SOURCE /) = /dev/cellr1 ]] || exit 1
[[ $(cat /sys/fs/ext4/cellr1/errors_count) = 0 ]] || exit 1
zcat /proc/config.gz | grep -Fx '# CONFIG_RTC_SYSTOHC is not set'
read -r _ _ local_ip _ <<< "${SSH_CONNECTION:?run via sudo with SSH_CONNECTION preserved}"
iface=$(ip -4 -o addr show scope global | awk -v ip="$local_ip" 'index($4, ip"/")==1 {print $2}')
[[ $iface =~ ^(wl|en)[a-zA-Z0-9]+$ && $(readlink -f "/sys/class/net/$iface/device/driver") = */ps3_jupiter_sta ]] || exit 1
wpa_cli -i "$iface" status | grep '^wpa_state=COMPLETED$'
cd "$(dirname "$0")"
sha256sum --quiet -c SHA256SUMS
mapfile -t debs < <(awk '{print "./"$2}' SHA256SUMS)
[[ ${#debs[@]} = 54 ]] || exit 1
# Pin the NTP daemon to the release without RTC writeback, including on fallback.
install -d /etc/systemd/system/systemd-timesyncd.service.d
printf '[Unit]\nConditionKernelVersion=6.18.67-cell-ai-wifi\n' >/etc/systemd/system/systemd-timesyncd.service.d/10-cell.conf
install -d -m755 /etc/systemd/journald.conf.d
printf '[Journal]\nSystemMaxUse=32M\nRuntimeMaxUse=8M\nRuntimeMaxFileSize=2M\n' >/etc/systemd/journald.conf.d/20-cell.conf
export DEBIAN_FRONTEND=noninteractive
apt-get -y --no-install-recommends --no-remove --no-upgrade install "${debs[@]}"
dpkg --audit
systemctl daemon-reload
systemctl enable --now systemd-timesyncd.service
systemctl restart systemd-journald.service
systemctl is-active ssh systemd-networkd systemd-resolved systemd-timesyncd
locale
timedatectl
cat /proc/swaps
grep -E 'MemAvailable|MemTotal|SwapFree' /proc/meminfo
df -h /
cat /sys/fs/ext4/cellr1/errors_count
