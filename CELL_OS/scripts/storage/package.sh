#!/bin/bash
# Build the host CLI and shell collector as a reproducible source distribution.
set -euo pipefail
cd "$(dirname "$0")/../.."
source configs/versions.env
out=${1:-build/storage-package}
mkdir -p "$out"
tar --sort=name --format=ustar --mtime="@$SOURCE_DATE_EPOCH" --owner=0 --group=0 --numeric-owner \
    -cf - scripts/cell-storage scripts/storage/collect.sh scripts/storage/storage.py \
    | gzip -n -9 > "$out/cell-storage.tar.gz"
(cd "$out" && sha256sum cell-storage.tar.gz > SHA256SUMS)
