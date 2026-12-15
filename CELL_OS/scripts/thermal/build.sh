#!/bin/bash
# Offline prototype only. Run from a private workspace in the CELL container.
# source, kernel, test-root and dist must be independent copies (see docs).
set -euo pipefail
out=$PWD
[[ $out = /work/cell-thermal.* && $(realpath .) = "$out" ]]
for d in source kernel test-root dist; do
    [[ -d $d && $(realpath "$d") = "$out/$d" ]]
done
[[ $(realpath kernel/source) = "$out/source" ]]
source /project/configs/versions.env
export ARCH=powerpc CROSS_COMPILE=powerpc64-linux-gnu-
export KBUILD_BUILD_USER=cell KBUILD_BUILD_HOST=builder KBUILD_BUILD_VERSION=1
export SOURCE_DATE_EPOCH KBUILD_BUILD_TIMESTAMP="$(date -u -d @"$SOURCE_DATE_EPOCH")"
mkdir -p logs
sm=source/drivers/ps3/ps3-sys-manager.c
echo "7e84674cb8f4b8bd21fa2548a55860b0d4cf73b1f0f809db01af990eab902947  $sm" | sha256sum -c -
install -m 644 scripts/thermal/ps3-sm-temperature.h source/drivers/ps3/
patch -p1 --fuzz=0 -d source < patches/optional-ps3-sm-temperature.patch
echo "6da10c221526c225750e42bc91f6cb179f777e20279e20f0c401107b81a61b2f  $sm" | sha256sum -c -
python3 tests/check-ps3-sm-driver.py
source/scripts/config --file kernel/.config --enable HWMON
make -s -C source O="$out/kernel" olddefconfig
grep -qx 'CONFIG_HWMON=y' kernel/.config
grep -qx 'CONFIG_PS3_SYS_MANAGER=y' kernel/.config
grep -qx 'CONFIG_PS3_VUART=y' kernel/.config
python3 /project/tests/check-region-policy.py source/drivers/block/ps3disk.c
python3 /project/tests/check-r1-window.py source/drivers/block/ps3disk.c
nice -n 15 make -C source O="$out/kernel" -j2 zImage modules >logs/kernel.log 2>&1 || {
    tail -40 logs/kernel.log; exit 1
}
make -s -C source O="$out/kernel" kernelrelease > dist/kernel.release
[[ $(cat dist/kernel.release) = "$LINUX-cell-ai-wifi" ]]
cp -L kernel/arch/powerpc/boot/zImage dist/zImage
powerpc64-linux-gnu-strip -s -o dist/vmlinux kernel/vmlinux
cp kernel/.config dist/kernel.config
powerpc64-linux-gnu-nm kernel/drivers/ps3/ps3-sys-manager.o >logs/symbols
grep ' sm_temp_read$' logs/symbols
grep -E ' U \.?devm_hwmon_device_register_with_info$' logs/symbols
python3 - <<'PY'
from pathlib import Path
import gzip
for f in ("dist/vmlinux", "dist/zImage"):
    image = Path(f).read_bytes()
    assert b"ps3_sys_manager.temperature\0" in image, f
    assert b"ps3sm\0" in image and b"temperature channel %d failed" in image, f
    start = image.index(b"IKCFG_ST" + bytes.fromhex("1f8b")) + 8
    end = image.index(b"IKCFG_ED", start)
    assert gzip.decompress(image[start:end]) == Path("dist/kernel.config").read_bytes()
    print(f, "includes the temperature driver and the verified config")
PY
sha256sum dist/zImage dist/kernel.config
CELL_VERIFY_SRC="$out/source" CELL_VERIFY_OBJ="$out/kernel" \
    CELL_VERIFY_DIST="$out/dist" CELL_VERIFY_TMP="$out" CELL_VERIFY_ROOT="$out/test-root" \
    CELL_VERIFY_PROFILE=wifi bash scripts/verify.sh >logs/verify.log 2>&1 || {
    grep -vE 'SHA256:|ssh-ed' logs/verify.log | tail -20
    exit 1
}
tail -1 logs/verify.log
