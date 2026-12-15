#!/bin/bash
set -euo pipefail
cd /work/stage02
release=$(cat dist/kernel.release)
[[ $release = 6.18.67-cell-ai-wifi ]]
(cd upstream && sha256sum -c ../configs/wifi/upstream.sha256)
mkdir -p driver
cp upstream/{Makefile,ps3_*.[ch]} driver/
patch -d driver --fuzz=0 -p1 < patches/jupiter-6.18.patch
make -s -C "$PWD/kernel" M="$PWD/driver" ARCH=powerpc CROSS_COMPILE=powerpc64-linux-gnu- -j2 modules
target=modules/lib/modules/$release
mkdir -p "$target/extra"
for name in ps3_jupiter ps3_jupiter_sta; do
    powerpc64-linux-gnu-strip --strip-debug -o "$target/extra/$name.ko" "driver/$name.ko"
    [[ $(modinfo -F vermagic "$target/extra/$name.ko" | cut -d' ' -f1) = "$release" ]]
    modinfo -F alias "$target/extra/$name.ko" | grep 'v054Cp036F'
done
modinfo -F depends "$target/extra/ps3_jupiter_sta.ko" | grep -w ps3_jupiter
depmod -b "$PWD/modules" -e -F kernel/System.map "$release" 2>logs/depmod.log
if [[ -s logs/depmod.log ]]; then cat logs/depmod.log; exit 1; fi
modprobe -d "$PWD/modules" -S "$release" --show-depends ps3_jupiter_sta
modprobe -d "$PWD/modules" -S "$release" --show-depends ps3vram
mkdir -p dist/modules
cp "$target"/extra/*.ko "$target"/kernel/drivers/block/ps3vram.ko dist/modules/
cp "$target"/modules.{order,builtin,builtin.modinfo} dist/modules/
(cd dist/modules && sha256sum *.ko modules.* > SHA256SUMS)
