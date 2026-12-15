#!/bin/bash
set -euo pipefail
export ARCH=powerpc CROSS_COMPILE=powerpc64-linux-gnu- KBUILD_BUILD_USER=cell KBUILD_BUILD_HOST=builder KBUILD_BUILD_VERSION=1
source /project/configs/versions.env
export SOURCE_DATE_EPOCH KBUILD_BUILD_TIMESTAMP="$(date -u -d @"$SOURCE_DATE_EPOCH")"
src=/work/linux-$LINUX
mkdir -p /work/logs /work/dist /work/kernel
cd /project/sources
echo "$LINUX_SHA256  linux-$LINUX.tar.xz" | sha256sum -c -
if [[ ! -e $src/.cell-patched ]]; then
  mkdir -p "$src"
  tar xf "linux-$LINUX.tar.xz" --strip-components=1 -C "$src"
  cd "$src"
  grep -F 'offset += bvec.bv_len;' drivers/block/ps3disk.c
  patch --fuzz=0 -p1 < /project/patches/0001-ps3disk-confirmed-otheros.patch
  touch .cell-patched
fi
cd "$src"
if [[ ! -e .cell-spufs-patched ]]; then
    patch --fuzz=0 -p1 < /project/patches/0002-spufs-gang-lifetime.patch
    touch .cell-spufs-patched
fi
if [[ ! -e .cell-vdso-elfv1-patched ]]; then
    patch --fuzz=0 -p1 < /project/patches/0003-powerpc-vdso-getrandom-elfv1.patch
    touch .cell-vdso-elfv1-patched
fi
obj=/work/kernel
make O="$obj" ps3_defconfig
scripts/kconfig/merge_config.sh -m -O "$obj" "$obj/.config" /project/configs/ps3linux-6.18.62.config /project/configs/kernel.fragment > /work/logs/kconfig-merge.log
make O="$obj" olddefconfig
while IFS= read -r setting; do
  grep -Fxq "$setting" "$obj/.config" || { echo "unresolved setting: $setting"; exit 1; }
done < /project/configs/kernel.fragment
make -j2 O="$obj" zImage modules
version=$(make -s O="$obj" kernelrelease)
make O="$obj" INSTALL_MOD_PATH=/work/modules INSTALL_MOD_STRIP=1 modules_install
powerpc64-linux-gnu-strip -s -o /work/dist/vmlinux "$obj/vmlinux"
cp -L "$obj/arch/powerpc/boot/zImage" /work/dist/zImage
cp "$obj/.config" /work/dist/kernel.config
printf '%s\n' "$version" > /work/dist/kernel.release
file /work/dist/{vmlinux,zImage}
