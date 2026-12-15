#!/bin/bash
# Only regular files. Exercise absolute on-disk offsets, including both ends of VFLASH.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
python3 - <<'PY'
import hashlib
from pathlib import Path
mib = 1 << 20
group = hashlib.sha256(bytes(mib)).hexdigest()
piece = hashlib.sha256(bytes(65536)).hexdigest()
Path("reference").write_text("0" * 64 + "\n" + (" ".join([group] + [piece] * 16) + "\n") * 256)
with open("disk", "wb") as disk:
    disk.truncate(4096 + 256 * mib)
    for pos in (4096, 4096 + 256 * mib - 1):
        disk.seek(pos)
        disk.write(b"X")
PY
shell=("$@")
if (( ! ${#shell[@]} )); then shell=(bash); fi
"${shell[@]}" "$root/scripts/region1/vflash-diagnose" disk reference > log
grep -qx 'VFLASH group 0, physical LBA 8; 4 KiB reads: same differing data' log
grep -qx 'Differing 64 KiB pieces start at physical LBAs: 8' log
grep -qx 'Differing 64 KiB pieces start at physical LBAs: 524168' log
grep -qx 'VFLASH diagnostic: 2 / 256 groups differ. Write gate remains closed.' log
echo 'PASS: first and last VFLASH pieces localized using independent reads'
