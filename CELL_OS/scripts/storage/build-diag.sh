#!/bin/bash
# Optional kernel for the existing CELL USB initramfs. Run inside the CELL builder.
set -euo pipefail
source /project/configs/versions.env
base=/work/linux-$LINUX
out=/work/storage-diag
src=$out/source
obj=$out/kernel
mkdir -p "$src" "$obj" "$out/dist" "$out/logs"
# The normal kernel source is already patched and configured. Linked files are
# inputs only. Make a private driver file via rename before building out of tree.
if [[ ! -e $src/Makefile ]]; then cp -al "$base/." "$src/"; fi
patch --fuzz=0 -o "$out/ps3disk.c.new" "$base/drivers/block/ps3disk.c" < /project/patches/optional-ps3disk-storage-audit.patch
mv -f "$out/ps3disk.c.new" "$src/drivers/block/ps3disk.c"
export ARCH=powerpc CROSS_COMPILE=powerpc64-linux-gnu-
export KBUILD_BUILD_USER=cell KBUILD_BUILD_HOST=builder KBUILD_BUILD_VERSION=1
export SOURCE_DATE_EPOCH KBUILD_BUILD_TIMESTAMP="$(date -u -d @"$SOURCE_DATE_EPOCH")"
cp /work/kernel/.config "$obj/.config"
make -s -C "$src" O="$obj" olddefconfig
cmp /work/kernel/.config "$obj/.config"
make -s -j2 -C "$src" O="$obj" zImage modules
cp -L "$obj/arch/powerpc/boot/zImage" "$out/dist/zImage"
powerpc64-linux-gnu-strip -s -o "$out/dist/vmlinux" "$obj/vmlinux"
cmp /work/kernel/Module.symvers "$obj/Module.symvers"
# Give verify.sh a private copy of release files that it reads.
for f in /work/dist/*; do
    dest=$out/dist/${f##*/}
    [[ -e $dest ]] || ln -s "$f" "$dest"
done
CELL_VERIFY_SRC="$src" CELL_VERIFY_OBJ="$obj" CELL_VERIFY_DIST="$out/dist" CELL_VERIFY_TMP="$out" \
    bash /project/scripts/verify.sh
(cd "$out/dist" && sha256sum zImage vmlinux > ../diagnostic.sha256)
