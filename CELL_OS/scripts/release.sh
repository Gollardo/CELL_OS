#!/bin/bash
set -euo pipefail
source /project/configs/versions.env
d=/work/dist
cd "$d"
install -m 755 /project/scripts/{install-otheros,petitboot-usb.sh} .
install -m 644 /project/configs/{otheros,usb}.yaboot.conf .
tar -C /work/modules --sort=name --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 \
    --exclude=build --exclude=source -cf - lib/modules | gzip -n -9 > modules.tar.gz
dpkg-query -W > builder-packages.tsv
{
    echo "kernel=v$LINUX"
    echo "kernel_archive_sha256=$LINUX_SHA256"
    echo "kernel_release=$(cat kernel.release)"
    echo "releng=caf175e4fecf05cc200f8650fc2d56d425f1ab7f"
    echo "setsid=c9892f1a528ff45064b826c3057951c20cf99aa3"
    echo "target=Debian Ports sid ppc64 big-endian ELFv1"
    echo "package_snapshot=$PORTS_SNAPSHOT"
    echo "builder_base=$BASE"
    echo "toolchain=$(powerpc64-linux-gnu-gcc --version | head -n1)"
    echo "emulator=$(/work/qemu-ppc64-cell --version | head -n1) (970 HID5 patch)"
    echo "qemu_sha256=$(sha256sum /work/qemu-ppc64-cell | cut -d' ' -f1)"
    echo "target_packages=$(wc -l <target-packages.tsv)"
    echo "owner_key=$(ssh-keygen -lf /project/owner.pub | cut -d' ' -f2)"
    echo "ssh_test=qemu-system-ppc64 pSeries PPC970, Debian test kernel 7.3.5, private loopback"
    echo "build_revision=2"
    echo "hardware_boot=revision_1_reached_systemd_then_SIGILL;revision_2_pending"
    sha256sum /project/patches/*.patch
} > manifest.txt
mkdir -p logs
for file in kernel kernel-final kconfig-merge qemu rootfs-clean seed-broker uml-final uml-broker-final ssh-powerpc repack cache-test configure initramfs image verify; do
    if [[ -f /work/logs/$file.log ]]; then cp "/work/logs/$file.log" "logs/$file.log"; fi
done
find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS
sha256sum --quiet -c SHA256SUMS
