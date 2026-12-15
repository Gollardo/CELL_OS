#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
(cd dist && sha256sum -c ../scripts/target.sha256)
python3 tests/inputs.py
build/upstream build/stories15M.bin -z build/llama2.c/tokenizer.bin \
  -n 68 -t 0 -s 42 -i "Once upon a time" > build/upstream.txt
build/reference build/stories15M.bin build/llama2.c/tokenizer.bin \
  build/reference.logits >build/reference.txt 2>build/reference.json
cmp build/reference.txt build/upstream.txt
/work/qemu-ppc64-cell -cpu 970 -L /work/rootfs dist/cell dist/stories15M.be.bin \
  dist/tokenizer.be.bin build/qemu.logits >build/qemu.txt 2>build/qemu.json
python3 tests/compare.py build/reference build/qemu

python3 tests/chat.py
