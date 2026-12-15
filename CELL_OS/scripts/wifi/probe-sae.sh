#!/bin/bash
# Run once as a transient service over wired SSH, from a private /run directory.
set -euo pipefail
export LC_ALL=C
iface=enu2i4
unit=cell-wifi@$iface.service
name=cell_jupiter_sae
file=$(dirname "$(realpath "$0")")/$name.ko
case ${3:-} in text) binary=0;; binary) binary=1;; *) exit 2;; esac
[[ $EUID = 0 && $(uname -r) = 6.18.67-cell-ai-wifi && $(uname -m) = ppc64 ]]
[[ $(findmnt -no SOURCE /) = /dev/cellr1 && $(cat /sys/fs/ext4/cellr1/errors_count) = 0 ]]
[[ $(cat /sys/class/net/eth0/carrier) = 1 && $(cat /sys/class/net/$iface/carrier) = 0 ]]
ip route get "${1:?wired client}" from "${2:?wired address}" | grep -qw eth0
[[ $(readlink -f "/sys/class/net/$iface/device/driver") = */ps3_jupiter_sta ]]
[[ ! -e /sys/module/$name && -e /sys/module/ps3_jupiter_mdns ]]
dmesg | grep -F 'firmware version: JUPITER-TWO-FW-20.0.12.p0' >/dev/null
check() {
    [[ -f $2 && ! -L $2 ]]
    printf '%s  %s\n' "$1" "$2" | sha256sum -c -
}
check eefe99caea3ca60d1a067a312ec0399ee5b8e29a5524be9edf51735c0753de3d "$(modinfo -n ps3_jupiter)"
check f0d88e2eadf40353068177fc171a37def5f2c4a13a93254f963acf282bb13e57 "$(modinfo -n ps3_jupiter_sta)"
check 89ecebb93453865fe153bdd6e6d159e53bda570a475e89a0394911232b59b40b "$file"
[[ $(modinfo -F vermagic "$file") = "$(modinfo -F vermagic ps3_jupiter)" ]]
[[ $(modinfo -F depends "$file") = ps3_jupiter ]]
systemctl is-active --quiet "$unit"
profiles=$(wpa_cli -i "$iface" list_networks | cut -f1-3 | sha256sum)
wpa_cli -i "$iface" status | grep -Ex 'wpa_state=(SCANNING|INACTIVE|DISCONNECTED)'
restore() {
    local failed=0
    if [[ -d /sys/module/$name ]]; then rmmod "$name" || failed=1; fi
    ip link set dev "$iface" up || failed=1
    systemctl start "$unit" || failed=1
    return "$failed"
}
trap restore EXIT
systemctl stop "$unit"
ip link set dev "$iface" down
sleep 2
[[ $(cat /sys/class/net/eth0/carrier) = 1 ]]
[[ $(cat /sys/class/net/$iface/operstate) = down ]]
# WEXT SIOCSIWAUTH on the idle interface. PSK is a positive control.
# Values from Linux 6.18 include/uapi/linux/wireless.h, struct iw_param.
perl - <<'PERL'
use strict;
use warnings;
use Socket qw(AF_INET SOCK_DGRAM);
socket(my $fd, AF_INET, SOCK_DGRAM, 0) or die "socket: $!";
for my $test (['PSK',3,2], ['MFP_REQUIRED',12,2], ['GROUP_MGMT_AES_CMAC',11,32]) {
    my ($name, $flag, $value) = @$test;
    my $request = pack('a16 l C C S x8', 'enu2i4', $value, 0, 0, $flag);
    my $result = ioctl($fd, 0x8B32, $request);
    die "WEXT control failed: $!" if $name eq 'PSK' && !defined($result);
    print "WEXT $name ", (defined($result) ? 'OK' : "$!"), "\n";
}
PERL
rc=0
trial() {
    local previous latest
    previous=$(dmesg | awk '/CELL Jupiter AKM / {last=$0} END {print last}')
    insmod "$file" probe=1 binary="$binary" sae_first="$1" || rc=$?
    if [[ -d /sys/module/$name ]]; then rmmod "$name"; fi
    latest=$(dmesg | awk '/CELL Jupiter AKM / {last=$0} END {print last}')
    if [[ $previous != "$latest" ]]; then echo "$latest"; else echo 'No new AKM report'; rc=1; fi
}
if ((binary)); then
    trial 0
else
    trial 1
    if [[ $rc = 0 ]]; then
        sleep 5
        trial 0
    fi
    sleep 5
fi
restore
trap - EXIT
[[ ! -e /sys/module/$name ]]
for _ in {1..15}; do
    if [[ $(wpa_cli -i "$iface" ping 2>/dev/null) = PONG ]]; then break; fi
    sleep 1
done
systemctl is-active ssh "$unit"
wpa_cli -i "$iface" status | grep '^wpa_state='
[[ $(wpa_cli -i "$iface" list_networks | cut -f1-3 | sha256sum) = "$profiles" ]]
echo 'Diagnostic module unloaded, original network list present.'
exit "$rc"
