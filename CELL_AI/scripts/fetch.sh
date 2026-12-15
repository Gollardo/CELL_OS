#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p build/llama2.c
cd build
src=https://raw.githubusercontent.com/karpathy/llama2.c/350e04fe35433e6d2941dce5a1f53308f87058eb
model=https://huggingface.co/karpathy/tinyllamas/resolve/0bd21da7698eaf29a0d7de3992de8a46ef624add
fetch() {
    if [ ! -f "$2" ]; then
        curl --fail --location --retry 3 --proto '=https' "$1" -o "$2.part"
        mv "$2.part" "$2"
    fi
}
fetch "$src/run.c" llama2.c/run.c
fetch "$src/tokenizer.bin" llama2.c/tokenizer.bin
fetch "$model/stories15M.bin" stories15M.bin
shasum -a 256 -c ../scripts/upstream.sha256
