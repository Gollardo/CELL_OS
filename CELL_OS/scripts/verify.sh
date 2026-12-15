#!/bin/bash
set -euo pipefail
source /project/configs/versions.env
root=${CELL_VERIFY_ROOT:-/work/rootfs}
d=${CELL_VERIFY_DIST:-/work/dist}
src=${CELL_VERIFY_SRC:-/work/linux-$LINUX}
obj=${CELL_VERIFY_OBJ:-/work/kernel}
tmp=${CELL_VERIFY_TMP:-/work}
version=$(cat "$d/kernel.release")
guest() { chroot "$root" /.cell-tools/qemu-ppc64 -cpu 970 "$@"; }
cd "$d"
case ${CELL_VERIFY_PROFILE:-base} in
    base) [[ $version = "$LINUX-cell-ai" ]];;
    wifi)
        [[ $version = "$LINUX-cell-ai-wifi" ]]
        grep -qx '# CONFIG_TRIM_UNUSED_KSYMS is not set' kernel.config
        grep -qx '# CONFIG_RTC_SYSTOHC is not set' kernel.config
        for driver in ps3_jupiter ps3_jupiter_sta; do
            test -s "$root/usr/lib/modules/$version/extra/$driver.ko"
        done
        guest /usr/sbin/wpa_supplicant -h | grep 'wext ='
        ;;
    *) exit 2;;
esac
[[ -d $root/usr/lib/modules/$version ]]
python3 /project/tests/check-region-policy.py "$src/drivers/block/ps3disk.c"
python3 /project/tests/check-vdso-getrandom.py "$obj/arch/powerpc/kernel/vdso" "$d/vmlinux"
cmp /project/configs/root/50-pid-max.conf "$root/etc/sysctl.d/50-pid-max.conf"
for elf in vmlinux "$root/usr/bin/dash" "$root/usr/bin/sudo" "$root/usr/sbin/sshd" "$root/usr/lib/systemd/systemd" "$root/usr/bin/busybox" "$root/usr/local/libexec/cell-region-copy"; do
    if [[ $elf = "$root/"* ]]; then
        elf="$root$(guest /usr/bin/readlink -f "${elf#"$root"}")"
    fi
    powerpc64-linux-gnu-readelf -h "$elf" > "$tmp/elf-header.txt"
    grep -Eq 'Class:.*ELF64' "$tmp/elf-header.txt"
    grep -Eq 'Data:.*big endian' "$tmp/elf-header.txt"
    grep -Eq 'Machine:.*PowerPC64' "$tmp/elf-header.txt"
done
python3 - <<'CHECK'
from pathlib import Path
import gzip
image = Path("vmlinux").read_bytes()
start = image.index(b"IKCFG_ST" + bytes.fromhex("1f8b")) + 8
end = image.index(b"IKCFG_ED", start)
if gzip.decompress(image[start:end]) != Path("kernel.config").read_bytes():
    raise SystemExit("IKCONFIG differs from kernel.config")
print("embedded IKCONFIG matches")
CHECK
# The PS3 bootwrapper can differ in ELF class from the payload.
file zImage | tee "$tmp/logs/boot-format.log"
powerpc64-linux-gnu-readelf -l zImage | grep LOAD
mod=$(find "$root/usr/lib/modules/$version" -name 'ps3vram.ko*' -print -quit)
[[ $(modinfo -F vermagic "$mod" | cut -d' ' -f1) = "$version" ]]
while IFS= read -r -d '' module; do
    [[ $(modinfo -F vermagic "$module" | cut -d' ' -f1) = "$version" ]]
done < <(find "$root/usr/lib/modules/$version" -name '*.ko*' -print0)
gunzip -c initramfs.gz | cpio -it > "$tmp/initramfs-files.txt"
for path in init bin/busybox bin/blkid lib64/ld64.so.1 dev/console; do grep -Fx "$path" "$tmp/initramfs-files.txt"; done
apps=$(guest /usr/bin/busybox --list)
for app in mount switch_root sh readlink grep seq sleep; do grep -Fxq "$app" <<< "$apps"; done
[[ $(guest /usr/bin/dpkg --print-architecture) = ppc64 ]]
[[ -z $(guest /usr/bin/dpkg --audit) ]]
guest /usr/bin/dash -c 'echo shell-ok'
echo hello | guest /usr/bin/grep -E '^he[l]+o$'
guest /usr/lib/systemd/systemd --version
guest /usr/sbin/sshd -V
guest /usr/bin/sudo -V >"$tmp/sudo-version.txt"
head -n1 "$tmp/sudo-version.txt"
powerpc64-linux-gnu-gcc -O2 -mcpu=cell -mno-vsx -fno-builtin /project/scripts/cache-test.c -o "$root/.cell-tools/cache-test"
guest /.cell-tools/cache-test
cmp /project/owner.pub "$root/home/cell/.ssh/authorized_keys"
ssh-keygen -lf "$root/home/cell/.ssh/authorized_keys"
[[ -z $(find "$root/etc/ssh" -name 'ssh_host_*key*' -print -quit) ]]
[[ $(stat -c '%a' "$root/home/cell/.ssh/authorized_keys") = 600 ]]
for service in ssh systemd-networkd systemd-resolved cell-swap; do
    systemctl --root="$root" is-enabled "$service.service"
done
test -x "$root/usr/local/sbin/install-otheros"
# The local installer and its exclusive writer must refuse the builder context.
if bash /project/scripts/install-otheros; then exit 1; fi
if guest /usr/local/libexec/cell-region-copy 512; then exit 1; fi
for image in rootfs.ext4.gz otheros.img.gz usb.img.gz; do gzip -t "$image"; done
printf 'PASS — offline checks on the builder. Hardware boot pending.\n'
