#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
source configs/versions.env
mkdir -p sources
cd sources
archive="linux-$LINUX.tar.xz"
if [[ ! -f $archive ]]; then
    curl -fL --retry 3 "https://cdn.kernel.org/pub/linux/kernel/v6.x/$archive" -o "$archive.part"
    echo "$LINUX_SHA256  $archive.part" | sha256sum -c -
    mv "$archive.part" "$archive"
fi
echo "$LINUX_SHA256  $archive" | sha256sum -c -
