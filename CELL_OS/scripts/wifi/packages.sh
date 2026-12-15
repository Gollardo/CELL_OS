#!/bin/bash
# In CELL, with configs/wifi copied into /work/stage02/configs.
set -euo pipefail
a=/work/stage02/ports
mkdir -p "$a"/{lists/partial,archives/partial,empty}
cd "$a"
sed 's|https://deb.debian.org/debian-ports|https://snapshot.debian.org/archive/debian-ports/20261209T000000Z|' /work/rootfs/etc/apt/sources.list > sid.list
cat > apt.conf <<'EOF'
Dir::Etc::parts "/work/stage02/ports/empty";
Dir::Etc::main "/dev/null";
Dir::Etc::sourceparts "/work/stage02/ports/empty";
Dir::Etc::sourcelist "/work/stage02/ports/sid.list";
Dir::State::lists "/work/stage02/ports/lists";
Dir::State::status "/work/rootfs/var/lib/dpkg/status";
Dir::Cache "/work/stage02/ports";
Dir::Cache::archives "/work/stage02/ports/archives";
APT::Architecture "ppc64";
APT::Architectures { "ppc64"; };
Acquire::Languages "none";
EOF
export APT_CONFIG="$a/apt.conf"
apt-get update --error-on=any
tools=(wpasupplicant wireless-tools iputils-ping curl wget git ca-certificates unzip xz-utils zstd file htop time kmod usbutils ethtool systemd-timesyncd)
apt-get -s --no-install-recommends install "${tools[@]}" > plan.txt
grep -q '^0 upgraded, 54 newly installed, 0 to remove' plan.txt
apt-get -y --no-install-recommends --no-remove --no-upgrade --download-only install "${tools[@]}"
cd archives
sha256sum -c ../../configs/wifi/ports.sha256
sha256sum -c ../../configs/wifi/wifi.sha256
