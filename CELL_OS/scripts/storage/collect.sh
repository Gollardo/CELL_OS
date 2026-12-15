#!/bin/sh
# Stream only storage metadata. No temporary files, mounts or configuration.
set -eu
export LC_ALL=C PATH=/usr/sbin:/usr/bin:/sbin:/bin
fail() { echo "cell-storage: $*" >&2; exit 1; }
[ "$(tr -d '\000' </proc/device-tree/model)" = SonyPS3 ] || fail "expected SonyPS3"
boot=other
root=$(findmnt -rn -o MAJ:MIN /)
case $(readlink -f "/sys/dev/block/$root") in */usb[0-9]*/*) boot=usb;; esac
printf 'SYSTEM %s %s %s %s\n' "$(uname -r)" "$(cat /sys/firmware/ps3/fw-version)" "$boot" "$(cat /sys/module/ps3disk/parameters/otheros_rw)"
parent=
labels=0
for disk in /sys/class/block/*; do
    [ -f "$disk/region_map" ] || continue
    [ ! -e "$disk/partition" ] || fail "partition has region_map"
    controller=$(readlink -f "$disk/device")
    [ "$(basename "$(readlink -f "$controller/driver")")" = ps3disk ] || fail "unexpected driver"
    [ "$(basename "$(readlink -f "$controller/subsystem")")" = ps3_system_bus ] || fail "unexpected bus"
    if [ -z "$parent" ]; then
        parent=$controller
        printf 'PARENT %s\n' "${parent##*/}"
        if [ -f "$disk/region_device" ]; then
            printf 'DEVICE %s\n' "$(cat "$disk/region_device")"
            while IFS= read -r row; do printf 'CATALOG %s\n' "$row"; done < "$disk/region_catalog"
        fi
    fi
    [ "$parent" = "$controller" ] || fail "multiple HDD controllers"
    name=${disk##*/}
    node=/dev/$name
    [ -b "$node" ] || fail "missing region node"
    read -r idx id start count write < "$disk/region_map"
    sectors=$(cat "$disk/size")
    logical=$(cat "$disk/queue/logical_block_size")
    printf 'REGION %s %s %s %s %s %s %s %s %s %s\n' "$name" "$idx" "$id" "$start" "$count" "$write" "$(cat "$disk/ro")" "$sectors" "$logical" "$(cat "$disk/queue/physical_block_size")"
    rc=0
    sig=$(blkid -p -o export "$node") || rc=$?
    fstype=$(printf '%s\n' "$sig" | sed -n 's/^TYPE=//p')
    pttype=$(printf '%s\n' "$sig" | sed -n 's/^PTTYPE=//p')
    printf 'PROBE %s %s %s %s\n' "$name" "$rc" "${fstype:--}" "${pttype:--}"
    if [ "$id:$start:$count:$logical" = "0:0:$sectors:512" ]; then
        [ "$idx" = 0 ] && [ "$count" -ge 8 ] || fail "unexpected whole-disk mapping"
        labels=$((labels+1))
        printf 'LABEL '
        od -An -v -tx1 -N4096 "$node" | tr -d ' \n'
        printf '\n'
    fi
done
[ -n "$parent" ] || fail "no CELL region_map"
[ "$labels" -le 1 ] || fail "ambiguous whole-disk view"
printf 'END\n'
