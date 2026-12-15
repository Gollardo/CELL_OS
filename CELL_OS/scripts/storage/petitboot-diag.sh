#!/bin/sh
# Manual fallback from the root of the diagnostic USB FAT in local Petitboot.
set -eu
[ "$#" = 0 ] && [ -t 0 ] && [ -z "${SSH_CONNECTION:-}" ] || exit 1
base=$(cd "$(dirname "$0")" && pwd -P)
cd "$base/boot"
sha256sum -c SHA256SUMS
kexec -l ./zImage --initrd=./initramfs.gz --append="ro cell.root=usb ps3disk.otheros_rw=0 video=ps3fb:mode:1669"
exec kexec -e
