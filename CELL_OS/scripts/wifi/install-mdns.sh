#!/bin/bash
# Load the companion on the running Wi-Fi kernel. Persist only after the Mac probe.
set -euo pipefail
rel=6.18.67-cell-ai-wifi
name=ps3_jupiter_mdns
dest=/usr/lib/modules/$rel/extra
unit=/etc/systemd/system/cell-wifi@enu2i4.service.d/40-mdns.conf
config=$'[Service]\nExecStartPre=-/usr/sbin/modprobe ps3_jupiter_mdns'
[[ $EUID = 0 && $(uname -r) = "$rel" && $(findmnt -no SOURCE /) = /dev/cellr1 ]] || exit 1
[[ $(cat /sys/fs/ext4/cellr1/errors_count) = 0 && -d /sys/module/ps3_jupiter_sta ]] || exit 1
[[ $(readlink -f /sys/class/net/enu2i4/device/driver) = */ps3_jupiter_sta ]] || exit 1
wpa_cli -i enu2i4 status | grep '^wpa_state=COMPLETED$'
cd "$(dirname "$0")"
check() {
    [[ -f $2 && ! -L $2 ]] || exit 1
    printf '%s  %s\n' "$1" "$2" | sha256sum -c -
}
check eefe99caea3ca60d1a067a312ec0399ee5b8e29a5524be9edf51735c0753de3d "$dest/ps3_jupiter.ko"
check f0d88e2eadf40353068177fc171a37def5f2c4a13a93254f963acf282bb13e57 "$dest/ps3_jupiter_sta.ko"
digest=d0a2601027e1797540a45694f90d010b7e8787111a2ff0f590a898f68c8a6a5a
check "$digest" "./$name.ko"
[[ $(modinfo -F vermagic "./$name.ko") = "$(modinfo -F vermagic ps3_jupiter)" ]] || exit 1
[[ $(modinfo -F depends "./$name.ko") = ps3_jupiter ]] || exit 1
case ${1:-} in
    probe)
        [[ ! -d /sys/module/$name ]] || exit 1
        insmod "./$name.ko"
        ;;
    persist)
        [[ $(cat /sys/module/$name/initstate) = live && -x /usr/sbin/modprobe ]] || exit 1
        [[ ! -L $unit && ! -L $dest/$name.ko ]] || exit 1
        [[ ! -e $unit || $(cat "$unit") = "$config" ]] || exit 1
        if [[ ! -e $dest/$name.ko ]]; then
            install -m644 "./$name.ko" "$dest/$name.ko"
        fi
        check "$digest" "$dest/$name.ko"
        depmod "$rel"
        [[ $(realpath "$(modinfo -n "$name")") = "$dest/$name.ko" ]] || exit 1
        modprobe --show-depends "$name"
        printf '%s\n' "$config" | install -Dm644 /dev/stdin "$unit"
        systemctl daemon-reload
        systemctl show cell-wifi@enu2i4 -p ExecStartPre | grep -F "/usr/sbin/modprobe $name"
        ;;
    *) exit 2 ;;
esac
systemctl is-active ssh systemd-resolved cell-wifi@enu2i4
wpa_cli -i enu2i4 status | grep '^wpa_state=COMPLETED$'
