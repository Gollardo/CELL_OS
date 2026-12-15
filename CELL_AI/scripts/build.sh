#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
(cd build && sha256sum -c ../scripts/upstream.sha256)
mkdir -p dist
flags=(-std=gnu11 -O3 -ffp-contract=off -fno-fast-math -fno-tree-vectorize -Wno-unknown-pragmas -Ibuild/llama2.c)
ppe=(-m64 -mbig-endian -mabi=elfv1 -mcpu=cell -mtune=cell -mno-vsx -mno-altivec)
gcc "${flags[@]}" build/llama2.c/run.c -lm -o build/upstream
gcc "${flags[@]}" src/cell.c -lm -o build/reference
powerpc64-linux-gnu-gcc "${flags[@]}" "${ppe[@]}" src/cell.c -lm -o dist/cell
powerpc64-linux-gnu-readelf -h dist/cell | grep -E 'Class:|Data:|Machine:|Flags:'
powerpc64-linux-gnu-gcc -v 2>&1 | tail -1
sha256sum src/cell.c dist/cell
(cd dist && sha256sum cell *.be.bin > SHA256SUMS)
gcc "${flags[@]}" src/chat.c -lm -o build/chat-reference
powerpc64-linux-gnu-gcc "${flags[@]}" "${ppe[@]}" src/chat.c -lm -o dist/cell-chat
(cd dist && sha256sum cell-chat stories15M.be.bin tokenizer.be.bin | sed -e 's|  cell-chat$|  bin/cell-chat|' -e 's|  \(.*bin\)$|  models/\1|' >chat.sha256)
