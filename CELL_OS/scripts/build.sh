#!/bin/bash
# Entry point inside a newly provisioned CELL container.
set -euo pipefail
cd /project
mkdir -p /work/logs
run_step() {
    local name=$1 script=$2
    bash "/project/scripts/$script.sh" 2>&1 | tee "/work/logs/$name.log"
}
bash /project/scripts/ssh-access.sh validate
test ! -e /work/rootfs || { echo 'A build exists. Use a fresh project volume for a clean rebuild.' >&2; exit 1; }
if [[ "${CELL_OFFLINE:-0}" = 1 ]]; then
    (cd sources && sha256sum -c ../configs/offline.sha256)
    install -m755 sources/qemu-ppc64-cell /work/qemu-ppc64-cell
    mkdir /work/rootfs
    tar --zstd --xattrs --acls --numeric-owner -xpf sources/sid-ppc64-first-stage.tar.zst -C /work/rootfs
else
    run_step qemu qemu
    run_step rootfs-clean rootfs-first
fi
run_step kernel-final kernel
run_step uml-final rootfs-second
run_step configure configure-root
run_step initramfs mkinitramfs
run_step image disk-image
run_step verify verify
run_step ssh-powerpc test-ssh
run_step release release
