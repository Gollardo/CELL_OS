#!/bin/bash
# Build the temporary diagnostic separately from the installed modules.
set -euo pipefail
cd /work/stage02
[[ $(cat dist/kernel.release) = 6.18.67-cell-ai-wifi ]]
sha256sum -c <<'HASH'
0c4a15f2acfa99085f65b913e19705aefa424ce2807b961fc9f4fa006780722c  kernel/.config
16afca1a70a4a9b8008d25d4aa78b2655bdaa7471a53e8ca167125b308d0d765  kernel/Module.symvers
eefe99caea3ca60d1a067a312ec0399ee5b8e29a5524be9edf51735c0753de3d  dist/modules/ps3_jupiter.ko
f0d88e2eadf40353068177fc171a37def5f2c4a13a93254f963acf282bb13e57  dist/modules/ps3_jupiter_sta.ko
HASH
(cd upstream && sha256sum --quiet -c ../configs/wifi/upstream.sha256)
mkdir -p sae dist/sae
cp scripts/wifi/jupiter-sae/{Makefile,cell_jupiter_sae.c} upstream/{ps3_eurus.h,ps3_jupiter.h} sae/
make -s -C "$PWD/kernel" M="$PWD/sae" KBUILD_EXTRA_SYMBOLS="$PWD/driver/Module.symvers" \
    ARCH=powerpc CROSS_COMPILE=powerpc64-linux-gnu- -j2 modules
file=cell_jupiter_sae.ko
powerpc64-linux-gnu-strip --strip-debug -o "dist/sae/$file" "sae/$file"
cd dist/sae
[[ $(modinfo -F vermagic "./$file") = "$(modinfo -F vermagic ../modules/ps3_jupiter.ko)" ]]
[[ $(modinfo -F depends "./$file") = ps3_jupiter ]]
powerpc64-linux-gnu-nm -u "$file"
sha256sum "$file" | tee SHA256SUMS
