#!/bin/bash
# Optional extended cross-check in an existing CELL build. stdout is JSON.
set -euo pipefail
(cd out && sha256sum --quiet -c manifest.sha256)
timeout 1150 /work/qemu-ppc64-cell -cpu 970 -L /work/rootfs out/trace-rows4 \
    dist/stories15M.be.bin dist/tokenizer.be.bin 256 | sha256sum | cmp - out/ref-256.sha
echo "QEMU 970, 256 positions OK" >&2
python3 toolchain/paired.py
