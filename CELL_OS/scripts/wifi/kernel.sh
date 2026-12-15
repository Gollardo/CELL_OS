#!/bin/bash
# Run only in CELL. Reuse the verified Dedicated source, never its output.
set -euo pipefail
source /project/configs/versions.env
base=/work/region1/dedicated
out=/work/stage02
mkdir -p "$out"/{kernel,dist,logs}
cd "$base"
sha256sum -c <<'HASH'
a92cc538cb98285917a181c8ffd841cee9614fe56cee0d2eb201e75b8a4f8c75  kernel/.config
31a706f280d59cf091361ed0d28083974049b36bcdc348b722277d54e6c7eb7c  kernel/Module.symvers
5ea4119170f6e5777f957adc9320b44a9905125aa4ba9b8d517c926a80c20441  dist/zImage
HASH
python3 /project/tests/check-region-policy.py source/drivers/block/ps3disk.c
python3 /project/tests/check-r1-window.py source/drivers/block/ps3disk.c
export ARCH=powerpc CROSS_COMPILE=powerpc64-linux-gnu-
export KBUILD_BUILD_USER=cell KBUILD_BUILD_HOST=builder KBUILD_BUILD_VERSION=1
export SOURCE_DATE_EPOCH KBUILD_BUILD_TIMESTAMP="$(date -u -d @"$SOURCE_DATE_EPOCH")"
obj=$out/kernel
cp kernel/.config "$obj/.config"
source/scripts/config --file "$obj/.config" --disable TRIM_UNUSED_KSYMS \
    --set-str LOCALVERSION -cell-ai-wifi --disable RTC_SYSTOHC
make -s -C source O="$obj" olddefconfig
diff -u kernel/.config "$obj/.config" || test $? = 1
grep -qx '# CONFIG_TRIM_UNUSED_KSYMS is not set' "$obj/.config"
grep -qx '# CONFIG_RTC_SYSTOHC is not set' "$obj/.config"
make -s -j2 -C source O="$obj" zImage modules
make -s -C source O="$obj" kernelrelease > "$out/dist/kernel.release"
test "$(cat "$out/dist/kernel.release")" = "$LINUX-cell-ai-wifi"
make -s -C source O="$obj" INSTALL_MOD_PATH="$out/modules" INSTALL_MOD_STRIP=1 modules_install
cp -L "$obj/arch/powerpc/boot/zImage" "$out/dist/zImage"
powerpc64-linux-gnu-strip -s -o "$out/dist/vmlinux" "$obj/vmlinux"
cp "$obj/.config" "$out/dist/kernel.config"
sha256sum "$out/dist/zImage" "$obj/Module.symvers"
