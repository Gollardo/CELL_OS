#!/bin/sh
# One-time boot from the local Petitboot shell, never from Debian or SSH.
set -eu
[ -t 0 ] && [ -t 1 ] && [ -z "${SSH_CONNECTION:-}" ] || exit 1
[ ! -e /run/systemd/system ] || exit 1
cd "$(dirname "$0")/cell-hdd"
hook=/etc/init.d/kexec
hook_hash=cccb525f10c81c9096038fac5c9435121bafa8e909d3c4a112bbf78f955b29bc
verify() {
    [ -f "$2" ] && [ ! -L "$2" ] &&
        printf '%s  %s\n' "$1" "$2" | sha256sum -c - || {
            echo "STOP: unexpected $2"
            exit 1
        }
}
verify "$hook_hash" "$hook"
verify 9bbd620503f7d52041aeaa7217b32a6602bbeab7b33fa99660335ca9a660b7f6 root.gz
verify 5d091d11a0a5d0703b77cbddb672929f287b177ff1f12392f5c0132af9c24078 ../../etc/yaboot.conf
args='ro cell.r1=hdd ps3disk.otheros_rw=0 ps3disk.region1_window=0 ps3disk.region1_full=1 video=ps3fb:mode:1669'
case ${0##*/} in
    therm)
        verify 4f25110e7fee2a68bb256715bc359a66ab0f868773318a735c3b2471c90f1dae zImage.thermal
        verify 69443c2d4fdf1af834134cb572b6f3d36afff07dc66e3f4ef3dd4b7ea3523dee zImage
        image=zImage.thermal
        args="$args cell.thermal=trial"
        ;;
    prev)
        # Recovery must still work when the default kernel is unreadable.
        verify 69443c2d4fdf1af834134cb572b6f3d36afff07dc66e3f4ef3dd4b7ea3523dee zImage.before-thermal
        image=zImage.before-thermal
        ;;
    *) exit 1 ;;
esac
if ! awk -v here="$(pwd -P)" '
    $1 ~ /^\/dev\/ps3/ && $4 ~ /(^|,)rw(,|$)/ {bad=1}
    $1 == "/dev/ps3db" && $3 == "ext4" && $4 ~ /(^|,)ro(,|$)/ {
        sub("^/var/petitboot/", "/tmp/petitboot/", $2)
        sub("^/var/petitboot/", "/tmp/petitboot/", here)
        if ($2 "/boot/cell-hdd" == here) ok=1
    }
    END {exit (bad || !ok)}' /proc/mounts; then
    echo 'STOP: expected read-only Petitboot HDD mount.'
    exit 1
fi
echo "CELL one-time boot: $image. The default stays R1MAINT."
if ! kexec -l "./$image" --initrd=./root.gz --append="$args"; then
    echo 'STOP: failed to load kernel.'
    exit 1
fi
[ "$(cat /sys/kernel/kexec_loaded)" = 1 ] || exit 1
cd /
exec "$hook" stop
