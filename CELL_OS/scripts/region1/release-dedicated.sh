#!/bin/bash
# Finish the dedicated build separately from the original 4 GiB experiment.
set -euo pipefail
out=/work/region1/dedicated
exec 9>"$out/build.lock"
flock -n 9
grep -q '^PASS' "$out/logs/verify.log"
grep -q '^PASS: ppc64 ext4 resize to 77552979 blocks' "$out/resize.log"
grep -q '^PASS: save, comparison' "$out/transaction.log"
python3 /project/tests/check-r1-handoff.py
python3 /project/tests/check-r1-window.py "$out/source/drivers/block/ps3disk.c"
python3 /project/tests/check-region-policy.py "$out/source/drivers/block/ps3disk.c"
grep -q 'module_param(region1_full, bool, 0444)' "$out/source/drivers/block/ps3disk.c"
cmp "$out/../kernel/Module.symvers" "$out/kernel/Module.symvers"
cmp /work/kernel/.config "$out/kernel/.config"
cmp "$out/kernel/arch/powerpc/boot/zImage" "$out/dist/zImage"
dir="$out/check-media"
mkdir -p "$dir"
for f in "$out/dist/"*; do
    dest=$dir/${f##*/}
    [[ -e $dest || ${f##*/} == initramfs.gz ]] || ln -s "$f" "$dest"
done
cp "$out/files/r1-initramfs.gz" "$dir/initramfs.gz"
CELL_VERIFY_SRC="$out/source" CELL_VERIFY_OBJ="$out/kernel" CELL_VERIFY_DIST="$dir" CELL_VERIFY_TMP="$out" \
  bash /project/scripts/verify.sh >"$out/logs/verify-dedicated.log" 2>&1
tail -1 "$out/logs/verify-dedicated.log"
for path in bin/r1-full bin/r1-dedicated bin/r1-blockdev bin/e2fsck bin/resize2fs bin/tune2fs bin/r1-io cell-r1.reference; do
    grep -Fx "$path" "$out/initramfs-files.txt"
done
mkdir -p "$out/release"
cd "$out/release"
install -m 644 "$out/dist/zImage" r1-full-zImage
install -m 644 "$dir/initramfs.gz" r1-full.gz
sha256sum r1-full-zImage r1-full.gz > SHA256SUMS
sha256sum -c SHA256SUMS
cat SHA256SUMS
