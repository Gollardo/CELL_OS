#!/bin/bash
# Test the new kernel with a private copy of the CELL userland.
set -euo pipefail
out=/work/stage02
cd "$out"
root=$out/test-root
release=$(cat dist/kernel.release)
[[ $release = 6.18.67-cell-ai-wifi ]]
if [[ ! -e $root ]]; then
    cp -a --reflink=auto /work/rootfs "$root"
fi
mkdir -p "$root/usr/lib/modules/$release"
cp -a "modules/lib/modules/$release/." "$root/usr/lib/modules/$release/"
# Only unpack signed, pinned payloads here. dpkg on target handles maintainer scripts.
(
    cd ports/archives
    sha256sum --quiet -c "$out/configs/wifi/ports.sha256"
    while read -r hash file; do dpkg-deb -x "$file" "$root"; done < "$out/configs/wifi/ports.sha256"
)
for archive in rootfs.ext4.gz otheros.img.gz usb.img.gz; do
    ln -sfn "/work/dist/$archive" "dist/$archive"
done
test -f dist/initramfs.gz
CELL_VERIFY_SRC=/work/region1/dedicated/source CELL_VERIFY_OBJ="$out/kernel" \
    CELL_VERIFY_DIST="$out/dist" CELL_VERIFY_TMP="$out" CELL_VERIFY_ROOT="$root" \
    CELL_VERIFY_PROFILE=wifi bash scripts/verify.sh >logs/verify.log 2>&1 || {
        grep -vE 'SHA256:|ssh-ed' logs/verify.log | tail -25
        exit 1
    }
tail -1 logs/verify.log
python3 /project/tests/check-r1-window.py /work/region1/dedicated/source/drivers/block/ps3disk.c
for cmd in /usr/bin/git /usr/bin/curl /usr/bin/file; do
    chroot "$root" /.cell-tools/qemu-ppc64 -cpu 970 "$cmd" --version | sed -n '1p'
done
cd dist
sha256sum zImage kernel.config kernel.release vmlinux initramfs.gz modules/*.ko > WIFI.SHA256
