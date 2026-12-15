#!/bin/bash
# Run in the installed Debian only. No raw device access, power or menu actions.
set -euo pipefail
export LC_ALL=C
umask 077
before=b57e6d1e3d2568eb775e6218678bb5bfa07a0ac9ed5034e8ddbf0274a43ed227
after=9bbd620503f7d52041aeaa7217b32a6602bbeab7b33fa99660335ca9a660b7f6
kernel=69443c2d4fdf1af834134cb572b6f3d36afff07dc66e3f4ef3dd4b7ea3523dee
oldkernel=5ea4119170f6e5777f957adc9320b44a9905125aa4ba9b8d517c926a80c20441
menu=5d091d11a0a5d0703b77cbddb672929f287b177ff1f12392f5c0132af9c24078
dir=/boot/cell-hdd
backup=$dir/root.gz.before-timer
conf=/etc/yaboot.conf
check() {
    [[ -f $2 && ! -L $2 ]] || exit 1
    printf '%s  %s\n' "$1" "$2" | sha256sum -c -
}
check_boot() {
    check "$kernel" "$dir/zImage"
    check "$oldkernel" "$dir/zImage.stage01"
    check "$menu" "$dir/menu"
    check "$menu" "$conf"
    check "$1" "$dir/root.gz"
}
preflight() {
    [[ $EUID = 0 && $(uname -m) = ppc64 && $(uname -r) = 6.18.67-cell-ai-wifi ]]
    grep -qw 'cell.r1=hdd' /proc/cmdline
    [[ $(findmnt -no SOURCE /) = /dev/cellr1 && $(findmnt -no FSTYPE /) = ext4 ]]
    [[ $(findmnt -T "$dir" -no TARGET) = / && $(realpath "$dir") = "$dir" ]]
    [[ $(cat /sys/fs/ext4/cellr1/errors_count) = 0 ]]
    local audit
    audit=$(dpkg --audit)
    [[ -z $audit ]]
}
publish() {
    local input=$1 stage
    check_boot "$before"
    check "$after" "$input"
    stage=$(mktemp -d "$dir/.autoboot.XXXXXXXX")
    install -m644 "$input" "$stage/root.gz"
    check "$after" "$stage/root.gz"
    gzip -t "$stage/root.gz"
    if [[ ! -e $backup && ! -L $backup ]]; then
        cp --reflink=never -p "$dir/root.gz" "$stage/backup"
        check "$before" "$stage/backup"
        ln -T "$stage/backup" "$backup"
        unlink "$stage/backup"
    fi
    sync -f "$dir"
    check "$before" "$backup"
    [[ ! "$backup" -ef "$dir/root.gz" ]]
    check_boot "$before"
    mv -T "$stage/root.gz" "$dir/root.gz"
    rmdir "$stage"
    sync -f "$dir"
    check_boot "$after"
    check "$before" "$backup"
}
[[ $# = 1 ]]
preflight
publish "$1"
