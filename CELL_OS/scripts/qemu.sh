#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
dir=/work/qemu-build
mkdir -p "$dir"
cd "$dir"
cat > /etc/apt/sources.list.d/cell-sources.list <<'LIST'
deb-src http://deb.debian.org/debian trixie main
deb-src http://deb.debian.org/debian trixie-updates main
deb-src http://deb.debian.org/debian-security trixie-security main
LIST
apt-get update -qq
apt-get install -y --no-install-recommends dpkg-dev python3-venv meson ninja-build pkg-config \
    libglib2.0-dev libpixman-1-dev libffi-dev zlib1g-dev libmount-dev libselinux1-dev libpcre2-dev
version='1:10.0.13+ds-0+deb13u1'
if [[ ! -d qemu-10.0.13+ds ]]; then
    if [[ -f /project/sources/qemu_10.0.13+ds-0+deb13u1.dsc ]]; then
        cp /project/sources/qemu_10.0.13+ds* .
    else
        apt-get source --download-only "qemu=$version"
    fi
    sha256sum -c /project/configs/qemu-source.sha256
    dpkg-source -x qemu_10.0.13+ds-0+deb13u1.dsc
fi
cd qemu-10.0.13+ds
if ! grep -q 'Match the 128-byte' target/ppc/cpu_init.c; then patch --fuzz=0 -p1 < /project/patches/qemu-10-970-cache.patch; fi
mkdir -p cell-build
cd cell-build
../configure --target-list=ppc64-linux-user --static --disable-docs --disable-werror --disable-download \
  --disable-install-blobs --disable-plugins --disable-tools --disable-system --disable-guest-agent
ninja -j2 qemu-ppc64
install -s qemu-ppc64 /work/qemu-ppc64-cell
