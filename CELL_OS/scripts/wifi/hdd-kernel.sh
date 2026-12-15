#!/bin/bash
# Owner-approved change to one file on mounted ext4. Never modify Petitboot or its menu.
set -euo pipefail
export LC_ALL=C
old=5ea4119170f6e5777f957adc9320b44a9905125aa4ba9b8d517c926a80c20441
new=69443c2d4fdf1af834134cb572b6f3d36afff07dc66e3f4ef3dd4b7ea3523dee
ram=b57e6d1e3d2568eb775e6218678bb5bfa07a0ac9ed5034e8ddbf0274a43ed227
menu=5d091d11a0a5d0703b77cbddb672929f287b177ff1f12392f5c0132af9c24078
dir=/boot/cell-hdd
conf=/etc/yaboot.conf
src=$(cd "$(dirname "$0")" && pwd -P)
check() {
    [[ -f $2 && ! -L $2 ]] || exit 1
    printf '%s  %s\n' "$1" "$2" | sha256sum -c -
}
check_menu() {
    check "$ram" "$dir/root.gz"
    check "$menu" "$dir/menu"
    check "$menu" "$conf"
}

preflight() {
    [[ $EUID = 0 && $(uname -m) = ppc64 ]] || exit 1
    [[ $(findmnt -no SOURCE /) = /dev/cellr1 && $(findmnt -no FSTYPE /) = ext4 ]] || exit 1
    [[ $(findmnt -T "$dir" -no TARGET) = / && $(realpath "$dir") = "$dir" ]] || exit 1
    [[ $(cat /sys/fs/ext4/cellr1/errors_count) = 0 ]] || exit 1
    [[ -z $(dpkg --audit) ]] || exit 1
    if systemctl is-active --quiet cell-stage02-tools.service; then exit 1; fi
    if [[ $1 = install ]]; then
        [[ $(uname -r) = 6.18.67-cell-ai-wifi ]] || exit 1
        grep -qw 'cell.r1=hdd' /proc/cmdline
        zcat /proc/config.gz | sha256sum | grep -q '^0c4a15f2acfa99085f65b913e19705aefa424ce2807b961fc9f4fa006780722c '
        grep -q '^ps3_jupiter_sta ' /proc/modules
        grep -q '^/dev/ps3vram' /proc/swaps
        grep -q '^/dev/zram0' /proc/swaps
        ip -4 -o addr show dev enu2i4 | grep -q 'inet '
        wpa_cli -i enu2i4 status | grep '^wpa_state=COMPLETED$'
    fi
}

publish() {
    local current desired input
    case "$1" in
        install) current=$old; desired=$new; input=$src/zImage;;
        rollback) current=$new; desired=$old; input=$dir/zImage.stage01;;
        *) exit 2;;
    esac
    check_menu
    check "$current" "$dir/zImage"
    check "$desired" "$input"
    if [[ $1 = install ]]; then
        if [[ ! -e $dir/zImage.stage01 ]]; then
            ln -T "$dir/zImage" "$dir/zImage.stage01"
        fi
        check "$old" "$dir/zImage.stage01"
        sync -f "$dir"
    fi
    stage=$(mktemp -d "$dir/.cell-kernel.XXXXXXXX")
    install -m644 "$input" "$stage/zImage"
    sync -f "$stage"
    check "$desired" "$stage/zImage"
    check "$current" "$dir/zImage"
    check_menu
    mv -T "$stage/zImage" "$dir/zImage"
    rmdir "$stage"
    sync -f "$dir"
    check "$desired" "$dir/zImage"
    check "$old" "$dir/zImage.stage01"
    check_menu
}
case ${1:-} in install|rollback) ;; *) exit 2;; esac
preflight "$1"
publish "$1"
