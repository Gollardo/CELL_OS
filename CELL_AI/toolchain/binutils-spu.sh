#!/bin/bash
set -euo pipefail
export LC_ALL=C
work=$(mktemp -d /work/spu-tools.XXXXXXXX)
cd "$work"
echo "$work"
pkg=binutils-source
version=2.44-3
meta=$(apt-cache show "$pkg=$version")
hash=$(printf '%s\n' "$meta" | awk '/^SHA256:/ {print $2; exit}')
file=$(printf '%s\n' "$meta" | awk '/^Filename:/ {print $2; exit}')
echo "$hash  $file"
test "$hash" = 5537e9ee460ac2c02a422efdf251f12b449febf0cc54dfbcca91417b694c135f
curl -fsSL --retry 2 --max-time 100 "https://deb.debian.org/debian/$file" -o source.deb
echo "$hash  source.deb" | sha256sum --check
dpkg-deb -x source.deb pkg
tar -xf pkg/usr/src/binutils/binutils-2.44.tar.xz
mkdir build
cd build
../binutils-2.44/configure --target=spu --disable-nls --disable-werror --disable-gdb --disable-gprof --disable-sim --disable-ld --disable-gold --disable-gprofng >configure.log 2>&1 || { tail -20 configure.log; exit 1; }
make -j2 MAKEINFO=true all-gas all-binutils >make.log 2>&1 || { tail -25 make.log; exit 1; }
gas/as-new --version | sed -n '1,5p'
binutils/objcopy --version |sed -n '1p'
sha256sum gas/as-new binutils/objcopy binutils/objdump
echo "Tool path $work/build"
