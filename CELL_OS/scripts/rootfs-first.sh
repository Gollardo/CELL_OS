#!/bin/bash
set -euo pipefail
source /project/configs/versions.env
mkdir -p /work/debs /work/logs
root=${1:-/work/rootfs}
case "$root" in /work/rootfs|/work/sid-seed|/work/sid-seed-final|/work/sid-seed-broker) ;; *) exit 2;; esac
mirror="https://snapshot.debian.org/archive/debian-ports/$PORTS_SNAPSHOT"
debootstrap --foreign --variant=minbase --arch=ppc64 --cache-dir=/work/debs \
  --keyring=/usr/share/keyrings/debian-ports-archive-keyring.gpg --force-check-gpg \
  --include=ca-certificates,dbus-broker,systemd-sysv,systemd,openssh-client,openssh-server,sudo,iproute2,udev,kmod,e2fsprogs,busybox-static,systemd-resolved \
  sid "$root" "$mirror"
