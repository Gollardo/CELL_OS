#!/bin/sh
# Local shell handoff on the measured OpenWrt/Petitboot image.
set -eu
[ -t 0 ] && [ -z "${SSH_CONNECTION:-}" ] || exit 1
mode=${1:-info}
kernel=r1-zImage
ramdisk=r1-initramfs.gz
manifest=SHA256SUMS
full=
case "$mode" in
    info) window=0;;
    maint|root) window=1;;
    full)
        kernel=r1-full-zImage
        ramdisk=r1-full.gz
        manifest=FULL.SHA256
        window=0
        mode=dedicated
        full=' ps3disk.region1_full=1'
        ;;
    *) echo 'Usage: sh r1-boot.sh info|maint|root|full' >&2; exit 1;;
esac
base=$(cd "$(dirname "$0")" && pwd -P)
cd "$base/boot"
if [ "$mode" = maint ] && [ -e FULL.SHA256 ]; then
    echo 'STOP: 4 GiB GameOS recovery is not available on the dedicated kit.' >&2
    exit 1
fi
sha256sum -c "$manifest"
hook=/etc/init.d/kexec
hook_hash=cccb525f10c81c9096038fac5c9435121bafa8e909d3c4a112bbf78f955b29bc
if ! printf '%s  %s\n' "$hook_hash" "$hook" | sha256sum -c -; then
    echo 'STOP: unrecognized Petitboot handoff script.' >&2
    exit 1
fi
# The platform hook syncs and unmounts filesystems. Check for mounted
# writable PS3 storage before handing control to it.
if ! awk '$1 ~ /^\/dev\/ps3/ && $4 ~ /(^|,)rw(,|$)/ {print $1, $2, $4; bad=1} END {exit bad}' /proc/mounts; then
    echo 'STOP: cannot confirm that mounted internal PS3 storage is read-only.' >&2
    exit 1
fi
echo 'Loading the CELL kernel and initramfs into RAM.'
if ! kexec -l "./$kernel" "--initrd=./$ramdisk" \
    --append="ro cell.r1=$mode ps3disk.otheros_rw=0 ps3disk.region1_window=$window$full video=ps3fb:mode:1669"; then
    echo 'STOP: kexec could not load the kernel.' >&2
    exit 1
fi
if [ "$(cat /sys/kernel/kexec_loaded)" != 1 ]; then
    echo 'STOP: Petitboot did not confirm a loaded kernel.' >&2
    exit 1
fi
cd /
echo 'Kernel loaded. Starting Petitboot USB shutdown and handoff.'
exec "$hook" stop
