#!/usr/bin/env bash
# Q08-01. Read-only inventory, no device opens, display changes or driver loads.
set -euo pipefail
export LC_ALL=C
uname -smr
cat /proc/fb
for p in /dev/fb0 /dev/dri /dev/dri/card0 /dev/dri/renderD128 /dev/ps3gpu /dev/ps3rsx /dev/ps3vram /dev/nvidia0; do
    if [[ -e "$p" ]]; then stat -Lc "%n %F" "$p"; else printf "absent %s\n" "$p"; fi
done
cat /sys/class/graphics/fb0/name /sys/class/graphics/fb0/virtual_size /sys/class/graphics/fb0/bits_per_pixel
grep -E '^(ps3vram|ps3gpu|ps3rsx|nouveau|drm|nvidia) ' /proc/modules | cut -d' ' -f1
zcat /proc/config.gz | grep -E '^(# )?CONFIG_(PPC_PS3|PS3_VRAM|FB_PS3|FB|DRM|DRM_NOUVEAU|PCI)(=| )'
grep -E '^/dev/(ps3vram|zram0) ' /proc/swaps | awk '{print $1,$3,$5}'
cat /proc/ps3vram
cat /sys/block/ps3vram/stat
