#!/bin/bash
set -euo pipefail
root=/work/rootfs
python3 /project/scripts/compact-bootstrap-index.py
restore_index() {
    local full
    for full in /work/*_binary-ppc64_Packages.full; do
        [[ -f $full ]] || continue
        base=${full##*/}
        mv "$full" "$root/var/lib/apt/lists/${base%.full}"
    done
}
trap restore_index EXIT
mkdir -p "$root/.cell-tools" "$root/usr/sbin" /work/uml-temp
if [[ -L $root/proc && $(readlink "$root/proc") == /proc ]]; then
    unlink "$root/proc"
    mkdir "$root/proc"
fi
printf '#!/bin/sh\nexit 101\n' > "$root/usr/sbin/policy-rc.d"
chmod 755 "$root/usr/sbin/policy-rc.d"
install /usr/bin/busybox "$root/.cell-tools/"
install /work/qemu-ppc64-cell "$root/.cell-tools/qemu-ppc64"
echo cell | chroot "$root" /.cell-tools/qemu-ppc64 -cpu 970 /bin/grep cell
install /usr/lib/uml/modules/*/kernel/fs/binfmt_misc.ko "$root/.cell-tools/"
install /project/scripts/uml-init "$root/.cell-tools/init"
export TMPDIR=/work/uml-temp
# This nested userspace kernel owns its proc, sysfs and binfmt registry.
timeout 90m linux.uml umid=cell01 uml_dir=/work/uml-temp mem=512M \
  rootfstype=hostfs rootflags=/work/rootfs root=/dev/root rw \
  init=/.cell-tools/init con0=fd:0,fd:1 con=null ssl=null </dev/null
test -f "$root/.cell-tools/second-stage.ok"
