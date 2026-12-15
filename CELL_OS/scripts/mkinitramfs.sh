#!/bin/bash
set -euo pipefail
source /project/configs/versions.env
root=/work/rootfs
d=/work/dist
tmp=$(mktemp -d /work/initramfs.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
mkdir -p bin dev sys proc root
install /project/scripts/initramfs/init .
install "$root/usr/bin/busybox" bin/busybox
# Debian busybox-static omits blkid. Include the actual target probe and
# the loader-resolved libraries, preserving their paths inside the initramfs.
install "$root/usr/sbin/blkid" bin/blkid
install -D "$root/lib64/ld64.so.1" ./lib64/ld64.so.1
chroot "$root" /.cell-tools/qemu-ppc64 -cpu 970 /lib64/ld64.so.1 --list /usr/sbin/blkid |
    awk '$2 == "=>" && $3 ~ /^\// { print $3 }' > "$tmp.libs"
while read -r lib; do install -D "$root$lib" ".$lib"; done < "$tmp.libs"
unlink "$tmp.libs"
install /work/qemu-ppc64-cell ./test-qemu
truncate -s 8M test.ext4
mke2fs -q -t ext4 -F -L CELLROOT test.ext4
[[ $(chroot . /test-qemu -cpu 970 /bin/blkid -p -s LABEL -o value /test.ext4) = CELLROOT ]]
unlink test.ext4
unlink test-qemu
mknod -m600 dev/console c 5 1
mknod -m666 dev/null c 1 3
find . -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
find . -print0 | LC_ALL=C sort -z | cpio --null -o --reproducible -H newc | gzip -n -9 > "$d/initramfs.gz"
install -m644 "$d/initramfs.gz" "$root/boot/"
