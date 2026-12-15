#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d
chmod 755 /usr/sbin/policy-rc.d
apt-get update
apt-get install -y --no-install-recommends build-essential gcc-powerpc64-linux-gnu binutils-powerpc64-linux-gnu bc bison flex libssl-dev libelf-dev kmod cpio gzip xz-utils zstd wget curl ca-certificates patch file debootstrap debian-ports-archive-keyring qemu-user qemu-system-ppc user-mode-linux e2fsprogs openssh-client python3 fakeroot busybox-static dosfstools mtools fdisk attr systemd faketime libc6-dev-ppc64-cross
mkdir -p /work/logs
dpkg-query -W > /work/logs/builder-packages.tsv
