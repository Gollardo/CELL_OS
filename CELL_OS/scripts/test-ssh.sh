#!/bin/bash
# Test the userland from the delivered ext4 image on an isolated PowerPC VM.
set -euo pipefail
source /project/configs/versions.env
pkg=linux-binary-7.3.5+deb14-powerpc64_7.3.5-1_ppc64.deb
tmp=$(mktemp -d /work/ssh-test.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
if [[ -f /project/sources/$pkg ]]; then
    cp "/project/sources/$pkg" .
else
    curl -fsSL --retry 3 "https://snapshot.debian.org/archive/debian-ports/$PORTS_SNAPSHOT/pool-ppc64/main/l/linux/$pkg" -o "$pkg"
fi
sha256sum -c /project/configs/ppc-test-kernel.sha256
dpkg-deb -x "$pkg" kernel
gzip -dc "${CELL_TEST_ROOTFS_GZ:-/work/dist/rootfs.ext4.gz}" | dd of=rootfs.ext4 bs=1M conv=sparse status=none
mkdir tree
debugfs -R "rdump / $tmp/tree" rootfs.ext4 > extract.log 2>&1
# rdump restores ownership after permissions, clearing set-ID bits under Linux.
sudo_mode=$(debugfs -R 'stat /usr/bin/sudo' rootfs.ext4 2>/dev/null | sed -n 's/.*Mode:  *\([0-7]*\) .*/\1/p')
[[ $sudo_mode = 04755 ]]
chmod "$sudo_mode" tree/usr/bin/sudo
mknod -m600 tree/dev/console c 5 1
cmp /project/owner.pub tree/home/cell/.ssh/authorized_keys
install /project/scripts/ppc-test-init tree/init
install /project/scripts/ssh-loopback tree/ssh-loopback
(cd tree && find . -print0 | cpio --null -o -H newc | gzip -1) > test.cpio.gz
timeout 8m qemu-system-ppc64 -machine pseries,accel=tcg -cpu 970 -m 1024 -smp 1 \
    -kernel kernel/usr/lib/modules/7.3.5+deb14-powerpc64/vmlinuz -initrd test.cpio.gz \
    -append 'console=hvc0 rdinit=/init panic=-1' -vga none -display none -nic none \
    -monitor none -serial stdio -no-reboot </dev/null | tee console.log
grep -qx 'CELL-SSH-VERIFIED' <(tr -d '\r' < console.log)
