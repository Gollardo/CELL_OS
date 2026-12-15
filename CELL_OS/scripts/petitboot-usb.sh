#!/bin/sh
# Manual fallback from the local Petitboot shell, on the supplied FAT partition.
# This stage loads the kernel into RAM. The maintenance init performs HDD checks.
set -eu
[ -t 0 ] && [ -z "${SSH_CONNECTION:-}" ] || { echo 'Local Petitboot console required.' >&2; exit 1; }
case "${1:-test}" in
    test) flags='cell.root=usb ps3disk.otheros_rw=0';;
    install) flags='cell.root=usb cell.install=1 ps3disk.otheros_rw=1';;
    *) echo 'Usage: sh petitboot-usb.sh [test|install]' >&2; exit 2;;
esac
base=$(cd "$(dirname "$0")" && pwd -P)
device=$(awk -v d="$base" '$2==d && $3=="vfat" {print $1}' /proc/mounts)
case "$device" in /dev/sd*1) ;; *) echo 'Run from the root of the CELL USB FAT partition.' >&2; exit 1;; esac
cd "$base/boot"
sha256sum -c SHA256SUMS
kexec -l ./zImage --initrd=./initramfs.gz --append="ro $flags video=ps3fb:mode:1669"
exec kexec -e
