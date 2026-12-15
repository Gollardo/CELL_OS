#!/bin/bash
# Assemble regular files only. No loop devices, mounts or host partition writes.
set -euo pipefail
source /project/configs/versions.env
cd "${1:-/work/dist}"
root=/work/rootfs
uuid=4e77501f-6466-4f4e-8247-4e0184c43b91
work=$(mktemp -d /work/images.XXXXXX)
trap 'rm -rf "$work"' EXIT
# Omit the builder's host executables and transient data from the target.
mkdir "$work/tree"
tar -C "$root" --exclude=./.cell-tools --exclude=./debootstrap --exclude='./*.core' --exclude=./qemu \
    --exclude=./var/log/'*' --exclude=./var/lib/apt/lists/'*' --exclude=./tmp/'*' \
    --xattrs --acls -cpf - . | tar -C "$work/tree" --xattrs --acls -xpf -
export E2FSPROGS_FAKE_TIME=$SOURCE_DATE_EPOCH
export TZ=UTC
# Make filesystem creation times and FAT directory timestamps repeatable.
export FAKETIME="$(date -u -d @"$SOURCE_DATE_EPOCH" '+%Y-%m-%d %H:%M:%S')"
export LD_PRELOAD=/usr/lib/x86_64-linux-gnu/faketime/libfaketime.so.1
export FAKETIME_DONT_FAKE_MONOTONIC=1
find "$work/tree" -xdev -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
ext="$work/rootfs.ext4"
truncate -s 1024M "$ext"
mke2fs -q -t ext4 -F -b 4096 -I 256 -L CELLROOT -U "$uuid" \
    -O none,has_journal,ext_attr,dir_index,filetype,extent,sparse_super,large_file \
    -E "lazy_itable_init=0,lazy_journal_init=0,hash_seed=$uuid" -d "$work/tree" "$ext"
e2fsck -fn "$ext"
dumpe2fs -h "$ext" > ext4-info.txt
python3 - <<'CHECK'
from pathlib import Path
allowed = set("has_journal ext_attr dir_index filetype extent sparse_super large_file".split())
features = next(line.split(":", 1)[1] for line in Path("ext4-info.txt").read_text().splitlines() if line.startswith("Filesystem features:"))
if set(features.split()) != allowed:
    raise SystemExit(f"unexpected ext4 features: {features}")
CHECK
for f in usr/bin/dash usr/bin/sudo usr/sbin/sshd usr/lib/systemd/systemd home/cell/.ssh/authorized_keys boot/vmlinux boot/initramfs.gz; do
    resolved=$(env -u LD_PRELOAD chroot "$root" /.cell-tools/qemu-ppc64 -cpu 970 /usr/bin/readlink -f "/$f")
    debugfs -R "dump $resolved $work/extracted" "$ext" >/dev/null 2>&1
    cmp "$work/extracted" "$work/tree$resolved"
    unlink "$work/extracted"
done
gzip -n -1 -c "$ext" > rootfs.ext4.gz
disk() {
    local mode=$1 fat_mib=$2 id=$3
    local fat="$work/$mode.fat" img="$work/$mode.img" menu="/project/configs/$mode.yaboot.conf"
    local boot_start=2048 boot_sectors=$((fat_mib*2048))
    local root_start=$((boot_start+boot_sectors)) root_sectors=$((1024*2048))
    truncate -s "${fat_mib}M" "$fat"
    mkfs.fat --invariant -F 16 -n CELLBOOT "$fat" >/dev/null
    mmd -i "$fat" ::/boot ::/etc
    mcopy -i "$fat" zImage initramfs.gz ::/boot/
    mcopy -i "$fat" "$menu" ::/etc/yaboot.conf
    if [[ $mode == usb ]]; then
        sha256sum zImage initramfs.gz > "$work/boot.sha256"
        mcopy -i "$fat" "$work/boot.sha256" ::/boot/SHA256SUMS
        mcopy -i "$fat" /project/scripts/petitboot-usb.sh ::/petitboot-usb.sh
        mmd -i "$fat" ::/install
        mcopy -i "$fat" otheros.img.gz "$work/image.info" "$work/SHA256SUMS" ::/install/
    fi
    fsck.fat -n "$fat"
    mcopy -i "$fat" ::/boot/zImage "$work/check"; cmp "$work/check" zImage; unlink "$work/check"
    mtype -i "$fat" ::/etc/yaboot.conf | tr -d '\r' | cmp - "$menu"
    truncate -s "$(((root_start+root_sectors)*512))" "$img"
    sfdisk "$img" <<TABLE
label: dos
label-id: $id
unit: sectors

start=$boot_start, size=$boot_sectors, type=0e, bootable
start=$root_start, size=$root_sectors, type=83
TABLE
    dd if="$fat" of="$img" bs=1M seek=1 conv=sparse,notrunc status=none
    dd if="$ext" of="$img" bs=1M seek=$((1+fat_mib)) conv=sparse,notrunc status=none
    cmp -n "$(stat -c%s "$fat")" -i "$((boot_start*512)):0" "$img" "$fat"
    cmp -n "$(stat -c%s "$ext")" -i "$((root_start*512)):0" "$img" "$ext"
    sfdisk --verify "$img"
    sfdisk --dump "$img" | sed "s|$work/||g" > "$mode.partitions"
    gzip -n -1 -c "$img" > "$mode.img.gz"
    if [[ $mode == otheros ]]; then
        echo "$(stat -c%s "$img") $(sha256sum "$img" | cut -d' ' -f1)" > "$work/image.info"
        (cd "$work"; sha256sum image.info) > "$work/SHA256SUMS"
        sha256sum otheros.img.gz >> "$work/SHA256SUMS"
    fi
}
disk otheros 40 0x43454c31
disk usb 256 0x43454c32
