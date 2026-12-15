#!/bin/bash
# Keep the release, diagnostic binaries and both original trees untouched.
set -euo pipefail
source /project/configs/versions.env
base=/work/linux-$LINUX
out=/work/region1
case ${1:-window} in
    window) ;;
    dedicated) out=/work/region1/dedicated;;
    *) exit 2;;
esac
src=$out/source
obj=$out/kernel
mkdir -p "$src" "$obj" "$out/dist" "$out/logs"
exec 9>"$out/build.lock"
flock -n 9
if [[ ! -e $src/Makefile ]]; then cp -al "$base/." "$src/"; fi
patch --fuzz=0 -o "$out/audit.c" "$base/drivers/block/ps3disk.c" < /project/patches/optional-ps3disk-storage-audit.patch
patch --fuzz=0 -o "$out/window.c" "$out/audit.c" < /project/patches/optional-ps3disk-region1-window.patch
if [[ ${1:-window} = dedicated ]]; then
    patch --fuzz=0 -o "$out/full.c" "$out/window.c" < /project/patches/optional-ps3disk-region1-full.patch
    mv -f "$out/full.c" "$out/window.c"
fi
mv -f "$out/window.c" "$src/drivers/block/ps3disk.c"
python3 /project/tests/check-region-policy.py "$src/drivers/block/ps3disk.c"
python3 /project/tests/check-r1-window.py "$src/drivers/block/ps3disk.c"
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
for f in /work/dist/*; do
    dest=$out/dist/${f##*/}
    [[ -e $dest ]] || ln -s "$f" "$dest"
done
CELL_VERIFY_SRC="$src" CELL_VERIFY_OBJ="$obj" CELL_VERIFY_DIST="$out/dist" CELL_VERIFY_TMP="$out" \
    bash /project/scripts/verify.sh >"$out/logs/verify.log" 2>&1
tail -1 "$out/logs/verify.log"
python3 /project/tests/check-r1-window.py "$src/drivers/block/ps3disk.c"
