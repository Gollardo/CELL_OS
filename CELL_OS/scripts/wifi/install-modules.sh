#!/bin/bash
# Stage ps3vram for the new release. Install Jupiter only *after* booting USB.
set -euo pipefail
rel=6.18.67-cell-ai-wifi
[[ $EUID = 0 && $(uname -m) = ppc64 && $(findmnt -no SOURCE /) = /dev/cellr1 ]] || exit 1
cd "$(dirname "$0")/modules"
sha256sum -c SHA256SUMS
for name in ps3vram ps3_jupiter ps3_jupiter_sta; do
    [[ $(modinfo -F vermagic "./$name.ko" | cut -d' ' -f1) = "$rel" ]] || exit 1
done
target=/usr/lib/modules/$rel
case ${1:-} in
    stage)
        [[ $(uname -r) = 6.18.67-cell-ai ]] || exit 1
        [[ ! -e $target ]] || exit 1
        install -Dm644 ps3vram.ko "$target/kernel/drivers/block/ps3vram.ko"
        for name in order builtin builtin.modinfo; do
            install -m644 "modules.$name" "$target/"
        done
        depmod "$rel"
        modprobe -S "$rel" --show-depends ps3vram
        ;;
    probe)
        [[ $(uname -r) = "$rel" ]] || exit 1
        grep -qw 'cell.r1=hdd' /proc/cmdline
        ip -4 addr show dev eth0 | grep -q 'inet '
        [[ $(cat /sys/fs/ext4/cellr1/errors_count) = 0 ]] || exit 1
        grep -q '^/dev/ps3vram' /proc/swaps
        install -d "$target/extra"
        install -m644 ps3_jupiter.ko ps3_jupiter_sta.ko "$target/extra/"
        depmod "$rel"
        modprobe ps3_jupiter
        modprobe ps3_jupiter_sta
        udevadm settle --timeout=10
        for path in /sys/class/net/*; do
            [[ $(readlink -f "$path/device/driver") = */ps3_jupiter_sta ]] || continue
            iface=${path##*/}
            ip link set dev "$iface" up
            sleep 1
            timeout 25 iwlist "$iface" scan | awk '/Cell [0-9]+ - Address:/ {n++} /WPA2 Version/ {w++} END {print "APs:", n+0, "WPA2:", w+0; exit !n}'
            exit 0
        done
        echo 'Jupiter interface missing' >&2
        exit 1
        ;;
    *) exit 2;;
esac
