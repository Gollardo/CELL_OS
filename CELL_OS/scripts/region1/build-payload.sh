#!/bin/bash
# Prepare only regular files in the builder. The released Debian image stays intact.
set -euo pipefail
source /project/configs/versions.env
out=${CELL_R1_OUT:-/work/region1}
case ${1:-all} in
    all|initramfs) ;;
    dedicated) out=/work/region1/dedicated;;
    *) echo "usage: $0 [all|initramfs|dedicated]" >&2; exit 2;;
esac
mkdir -p "$out/files"
tmp=$(mktemp -d "$out/payload.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
if [[ ${1:-all} = all ]]; then
    (cd /work/dist; grep -F '  ./rootfs.ext4.gz' SHA256SUMS | sha256sum --strict -c -)
    gzip -dc /work/dist/rootfs.ext4.gz > debian.ext4
    test "$(stat -c %s debian.ext4)" = 1073741824
    E2FSPROGS_FAKE_TIME="$SOURCE_DATE_EPOCH" tune2fs -U 2a241dd4-df42-4fc7-9daf-f0961f422996 -L CELLR1ROOT debian.ext4
    e2fsck -fn debian.ext4
    test "$(blkid -p -s LABEL -o value debian.ext4)" = CELLR1ROOT
    test "$(blkid -p -s UUID -o value debian.ext4)" = 2a241dd4-df42-4fc7-9daf-f0961f422996
    debugfs -R 'stat /sbin/init' debian.ext4 2>&1 | grep 'Inode:'
    gzip -n -1 -c debian.ext4 > "$out/files/debian-r1.ext4.gz"
fi
(cd /work/dist; grep -F '  ./initramfs.gz' SHA256SUMS | sha256sum --strict -c -)
mkdir initrd
cd initrd
gzip -dc /work/dist/initramfs.gz | cpio -idmu --quiet
install -m755 /project/scripts/region1/init init
python3 /project/scripts/region1/prepare-kit.py reference-template > cell-r1.reference
python3 /project/scripts/region1/prepare-kit.py maint-template > cell-r1.maint-reference
install -m755 /project/scripts/region1/vflash-diagnose bin/vflash-diagnose
powerpc64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror -mcpu=cell -mno-vsx /project/scripts/region1/r1-io.c -o bin/r1-io
powerpc64-linux-gnu-strip bin/r1-io
if [[ ${1:-all} = dedicated ]]; then
    root=/work/rootfs
    install -m644 /project/scripts/region1/r1-dedicated bin/r1-dedicated
    powerpc64-linux-gnu-gcc -static -O2 -Wall -Wextra -Werror -mcpu=cell -mno-vsx /project/scripts/region1/r1-full.c -o bin/r1-full
    powerpc64-linux-gnu-strip bin/r1-full
    /work/qemu-ppc64-cell -cpu 970 ./bin/busybox sh -n ./bin/r1-dedicated
    install /work/qemu-ppc64-cell ./test-qemu
    # Keep BusyBox's blockdev applet out of the dedicated lock path.
    install "$root/usr/sbin/blockdev" bin/r1-blockdev
    for tool in e2fsck resize2fs tune2fs; do
        install "$root/usr/sbin/$tool" "bin/$tool"
        chroot "$root" /.cell-tools/qemu-ppc64 -cpu 970 /lib64/ld64.so.1 --list "/usr/sbin/$tool" |
            awk '$2 == "=>" && $3 ~ /^\// { print $3 }' > "$tmp/deps"
        while read -r lib; do install -D "$root$lib" ".$lib"; done < "$tmp/deps"
        chroot . /test-qemu -cpu 970 /lib64/ld64.so.1 --list "/bin/$tool" >/dev/null
    done
    # glibc's default directories in the target archive need to work without ld.so.cache.
    chroot . /test-qemu -cpu 970 /bin/e2fsck -V
    chroot . /test-qemu -cpu 970 /bin/r1-blockdev --version | grep -F 'util-linux'
    unlink ./test-qemu
    bash /project/tests/check-r1-dedicated.sh /work/qemu-ppc64-cell -cpu 970 "$PWD/bin/busybox" sh
fi
powerpc64-linux-gnu-readelf -h bin/r1-io | grep 'big endian'
if /work/qemu-ppc64-cell -cpu 970 ./bin/r1-io deploy invalid; then exit 1; else test "$?" = 1; fi
/work/qemu-ppc64-cell -cpu 970 ./bin/busybox sh -n ./init
bash /project/tests/check-r1-witness.sh /work/qemu-ppc64-cell -cpu 970 "$PWD/bin/busybox" sh
bash /project/tests/check-r1-console.sh /work/qemu-ppc64-cell -cpu 970 "$PWD/bin/busybox" sh
apps=$(/work/qemu-ppc64-cell -cpu 970 ./bin/busybox --list)
for app in sha256sum seq grep basename readlink mount umount switch_root poweroff mktemp dd wc sync stat; do grep -qx "$app" <<< "$apps"; done
find . -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
find . -print0 | LC_ALL=C sort -z | cpio --null -o --reproducible -H newc | gzip -n -9 > "$out/files/r1-initramfs.gz"
