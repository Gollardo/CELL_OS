#!/bin/bash
# Finish only when the real experimental kernel, initramfs and root image pass.
set -euo pipefail
out=/work/region1
grep -q '^PASS' "$out/logs/verify.log"
python3 /project/tests/check-r1-window.py "$out/source/drivers/block/ps3disk.c"
python3 /project/tests/check-r1-handoff.py
install -m644 "$out/dist/zImage" "$out/files/r1-zImage"
install -m644 /project/configs/region1.yaboot.conf "$out/files/yaboot.conf"
install -m755 /project/scripts/region1/r1-boot.sh "$out/files/r1-boot.sh"
# Re-run normal verification with the exact initramfs that will be shipped.
dir=$out/check-media
mkdir -p "$dir"
for f in "$out/dist/"*; do
    dest=$dir/${f##*/}
    [[ -e $dest || ${f##*/} == initramfs.gz ]] || ln -s "$f" "$dest"
done
cp "$out/files/r1-initramfs.gz" "$dir/initramfs.gz"
CELL_VERIFY_SRC="$out/source" CELL_VERIFY_OBJ="$out/kernel" CELL_VERIFY_DIST="$dir" CELL_VERIFY_TMP="$out" \
    bash /project/scripts/verify.sh >"$out/logs/verify-media.log" 2>&1
tail -1 "$out/logs/verify-media.log"
CELL_TEST_ROOTFS_GZ="$out/files/debian-r1.ext4.gz" bash /project/scripts/test-ssh.sh > "$out/logs/debian-ssh.log" 2>&1
grep 'CELL-SSH-VERIFIED' "$out/logs/debian-ssh.log" | tail -1
cd "$out/files"
sha256sum r1-zImage r1-initramfs.gz debian-r1.ext4.gz yaboot.conf r1-boot.sh > SHA256SUMS
sha256sum --strict -c SHA256SUMS
