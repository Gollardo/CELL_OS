#!/bin/bash
# Build a second USB image using regular files only, in the CELL container.
set -euo pipefail
source /project/configs/versions.env
out=/work/storage-diag
release=/work/dist
(cd "$release" && sha256sum --strict -c SHA256SUMS)
(cd "$out/dist" && sha256sum --strict -c ../diagnostic.sha256)
mkdir -p "$out/media"
work=$(mktemp -d "$out/media.XXXXXX")
trap 'rm -rf "$work"' EXIT
img=$work/usb.img
gzip -dc "$release/usb.img.gz" > "$img"
sfdisk --dump "$img" > "$work/partitions"
read -r boot root < <(sfdisk --json "$img" | python3 -c '
import json,sys
t=json.load(sys.stdin)["partitiontable"]
p,q=t["partitions"]
assert t["label"]=="dos" and t["sectorsize"]==512 and p["start"]==2048 and q["start"]==p["start"]+p["size"]
print(p["start"],q["start"])')
fat="$img@@$((boot*512))"
# Verify unchanged root and disk header after editing the FAT copy.
root_hash() { tail -c "+$((root*512+1))" "$img" | sha256sum; }
before=$(root_hash)
export TZ=UTC FAKETIME="$(date -u -d @"$SOURCE_DATE_EPOCH" '+%Y-%m-%d %H:%M:%S')"
export LD_PRELOAD=/usr/lib/x86_64-linux-gnu/faketime/libfaketime.so.1 FAKETIME_DONT_FAKE_MONOTONIC=1
cp "$out/dist/zImage" "$work/zImage"
cp "$release/initramfs.gz" "$work/initramfs.gz"
(cd "$work"; sha256sum zImage initramfs.gz > SHA256SUMS)
mcopy -o -i "$fat" "$work/zImage" "$work/SHA256SUMS" ::/boot/
mcopy -o -i "$fat" /project/configs/storage-diag.yaboot.conf ::/etc/yaboot.conf
mdeltree -i "$fat" ::/install
mdel -i "$fat" ::/petitboot-usb.sh
mcopy -i "$fat" /project/scripts/storage/petitboot-diag.sh ::/petitboot-diag.sh
mcopy -i "$fat" /project/scripts/storage/collect.sh ::/cell-storage-inspect.sh
mtype -i "$fat" ::/cell-storage-inspect.sh | cmp - /project/scripts/storage/collect.sh
mtype -i "$fat" ::/etc/yaboot.conf | cmp - /project/configs/storage-diag.yaboot.conf
mtype -i "$fat" ::/petitboot-diag.sh | cmp - /project/scripts/storage/petitboot-diag.sh
for f in zImage initramfs.gz SHA256SUMS; do
    mcopy -i "$fat" "::/boot/$f" "$work/test-$f"
    cmp "$work/$f" "$work/test-$f"
done
! mdir -i "$fat" ::/install >/dev/null 2>&1 || exit 1
sfdisk --dump "$img" | cmp - "$work/partitions"
[[ $(root_hash) = "$before" ]]
dd if="$img" of="$work/boot.fat" bs=512 skip="$boot" count="$((root-boot))" status=none
fsck.fat -n "$work/boot.fat"
gzip -n -1 -c "$img" > "$work/usb-diag.img.gz"
gzip -t "$work/usb-diag.img.gz"
mv "$work/usb-diag.img.gz" "$out/media/"
(cd "$out/media"; sha256sum usb-diag.img.gz > SHA256SUMS)
