#!/bin/bash
set -euo pipefail
source /project/configs/versions.env
root=/work/rootfs
d=/work/dist
r=/project/configs/root
[[ -f $root/.cell-tools/second-stage.ok ]]
# Run a single guest ELF directly without touching host binfmt_misc.
guest() { chroot "$root" /.cell-tools/qemu-ppc64 -cpu 970 "$@"; }
[[ $(guest /usr/bin/dpkg --print-architecture) = ppc64 ]]
[[ -z $(guest /usr/bin/dpkg --audit) ]]
version=$(cat "$d/kernel.release")
mkdir -p "$root"/{boot,spu,dev,proc,sys,run} "$root/etc"/{systemd/network,ssh/sshd_config.d,sudoers.d,udev/rules.d}
mkdir -p "$root/usr/lib/modules"
cp -a "/work/modules/lib/modules/$version" "$root/usr/lib/modules/"
for link in build source; do
    path="$root/usr/lib/modules/$version/$link"
    if [[ -L $path ]]; then unlink "$path"; fi
done
depmod -b "$root" "$version"
install -m 644 "$d/vmlinux" "$root/boot/"
install -m 644 "$r/61-cell-ps3.rules" "$root/etc/udev/rules.d/"
install -m 644 "$d/kernel.config" "$root/boot/config-$version"
printf 'cell-ai-01\n' > "$root/etc/hostname"
printf '127.0.0.1 localhost\n127.0.1.1 cell-ai-01\n::1 localhost ip6-localhost\n' > "$root/etc/hosts"
if ! grep -q '^spu:' "$root/etc/group"; then groupadd --prefix "$root" --system spu; fi
spugid=$(awk -F: '$1=="spu" {print $3}' "$root/etc/group")
printf 'spufs /spu spufs gid=%s,mode=0770 0 0\n' "$spugid" > "$root/etc/fstab"
install -Dm644 "$r/50-pid-max.conf" "$root/etc/sysctl.d/50-pid-max.conf"
install -m644 "$r"/*.network "$root/etc/systemd/network/"
install -m644 "$r/sshd.conf" "$root/etc/ssh/sshd_config.d/10-cell.conf"
install -Dm644 "$r/ssh-keygen.conf" "$root/etc/systemd/system/ssh.service.d/10-cell.conf"
install -m644 "$r"/{cell-hostkeys,cell-swap}.service "$root/etc/systemd/system/"
install -Dm755 "$r/cell-swap" "$root/usr/local/sbin/cell-swap"
install -Dm755 /project/scripts/install-otheros "$root/usr/local/sbin/install-otheros"
mkdir -p "$root/usr/local/libexec"
powerpc64-linux-gnu-gcc -O2 -Wall -Wextra -Werror -mcpu=cell -mno-vsx -o "$root/usr/local/libexec/cell-region-copy" /project/scripts/region-copy.c
if ! grep -q '^cell:' "$root/etc/passwd"; then
    useradd --prefix "$root" --no-log-init --create-home --shell /bin/bash --groups sudo,spu cell
fi
ssh-keygen -lf /project/owner.pub
[[ $(wc -l < /project/owner.pub) = 1 ]]
uid=$(awk -F: '$1=="cell" {print $3}' "$root/etc/passwd")
gid=$(awk -F: '$1=="cell" {print $4}' "$root/etc/passwd")
install -d -o "$uid" -g "$gid" -m700 "$root/home/cell/.ssh"
install -o "$uid" -g "$gid" -m600 /project/owner.pub "$root/home/cell/.ssh/authorized_keys"
echo 'cell ALL=(ALL:ALL) NOPASSWD: ALL' > "$root/etc/sudoers.d/cell"
chmod 440 "$root/etc/sudoers.d/cell"
SYSTEMCTL_SKIP_SYSV=1 systemctl --root="$root" enable systemd-networkd.service systemd-resolved.service ssh.service cell-swap.service
systemctl --root="$root" disable ssh.socket || true
ln -sfn /run/systemd/resolve/stub-resolv.conf "$root/etc/resolv.conf"
rm -f "$root"/etc/ssh/ssh_host_* "$root/usr/sbin/policy-rc.d" "$root/var/lib/systemd/random-seed"
truncate -s0 "$root/etc/machine-id"
mkdir -p "$root/var/lib/dbus"
ln -sfn /etc/machine-id "$root/var/lib/dbus/machine-id"
# Keep the signed package set available for offline rebuilds outside the rootfs.
find "$root/var/cache/apt/archives" -type f -name '*.deb' -delete
install -m644 /usr/share/keyrings/debian-ports-archive-keyring.gpg "$root/usr/share/keyrings/"
printf 'deb [signed-by=/usr/share/keyrings/debian-ports-archive-keyring.gpg] https://deb.debian.org/debian-ports sid main\n' > "$root/etc/apt/sources.list"
guest /usr/bin/dpkg-query -W > "$d/target-packages.tsv"
