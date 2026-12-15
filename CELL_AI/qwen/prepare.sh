#!/bin/bash
# In an isolated checkout with qwen/ and experiments/. Expects Python 3.11+.
# Only HF data files, pinned commit. Does not import code from a model repo.
set -euo pipefail
umask 077
revision=ea3f2471cf1b1f0db85067f1ef93848e38e88c25
base=https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct/resolve/$revision
for name in model.safetensors tokenizer.json config.json LICENSE; do
    if [[ ! -f $name ]]; then
        curl --fail --retry 3 --proto '=https' --proto-redir '=https' -L "$base/$name" -o "$name.part"
        mv "$name.part" "$name"
    fi
done
sha256sum -c - <<'HASH'
f9523886352217ded3aeeef552b381af79d568c6d49a4b9e423288cea56b0a44  model.safetensors
c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539  tokenizer.json
b1e58593cd31852f7da5c2fc31ddf6135b9c066c0fd9177a4bbe95717083adff  config.json
HASH
python3 -m venv env
env/bin/python -m pip install --only-binary=:all: numpy==2.2.6 tokenizers==0.21.4
OPENBLAS_NUM_THREADS=2 env/bin/python qwen/reference.py "$@"
gcc -std=gnu11 -O3 -ffp-contract=off -fno-fast-math -fno-tree-vectorize -I. qwen/main.c -lm -o x86
n=$(env/bin/python -c 'import json; print(len(json.load(open("reference.json"))["output"]))')
./x86 model.safetensors input.ids "$n" >x86.jsonl
env/bin/python qwen/check.py .
