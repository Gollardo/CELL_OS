#!/bin/bash
# Run in a fresh directory in cell-ai-stage01, argument = private binutils build.
set -euo pipefail
export LC_ALL=C
exec 3>&1 1>&2
tools=$1
mkdir out
kind=${2:-probe}
phase=3
policy=
case $kind in
    scale) policy=255 ;;
    quickstart) policy=0 ;;
    split1|split3|split6|split11) policy=${kind#split} ;;
esac
full=0
if [[ $kind == hybrid || $kind == pipelined || -n $policy ]]; then full=1; fi
extras=()
assemble() {
    local variant=$1 hash=$2
    "$tools/gas/as-new" "--defsym=${variant^^}=1" -o "$variant.o" "experiments/spu/${3:-worker}.s"
    "$tools/binutils/objdump" -dr "$variant.o" >"out/$variant.asm"
    grep -q 'elf32-spu' "out/$variant.asm"
    if grep -q 'R_SPU' "out/$variant.asm"; then exit 1; fi
    "$tools/binutils/objcopy" -O binary -j .text "$variant.o" "$variant"
    echo "$hash  $variant" | sha256sum -c -
    extras+=("$variant")
}
if [[ $kind == tiles || $kind == direct || $kind == mapped || $kind == reuse || $kind == pipeline || $kind == dispatch ]]; then
    phase=4
    assemble tiles f334d499f3f83962c80566679929e217c3f3350dac8dcadd67b9f88a679c9259
fi
if [[ $kind == direct ]]; then
    phase=5
    assemble direct 5e82a09804af2194b8fa701f49deffee3f77347e92f8dd2949ea299062906449 stream
elif [[ $kind == mapped || $kind == reuse || $full == 1 || $kind == pipeline || $kind == dispatch ]]; then
    phase=6
    assemble mapped 6f18597de711e04c298d6d3474dbb81aa9f81735a876ba71fea80d2d4d87f645 stream
    if [[ $kind == pipeline || $kind == pipelined || $kind == dispatch || -n $policy ]]; then
        phase=8
        assemble pipeline 8cf091da3bf9184466ff5b0d4627593e14fa9143a5975a1a060f72ad4af141fa stream
        if [[ $kind == dispatch || -n $policy ]]; then
            assemble quick 087453f942927e36404313677fb5921ecccdd88a2a7910e747752492c52d0dfd stream
            cmp <(tail -c +13 pipeline) <(tail -c +13 quick)
        fi
    elif [[ $kind == reuse ]]; then
        phase=7
        assemble reuse fd635bf1372d05f2b39246d55eaa8b4ec958141074d401e39250b8e87ae5b818 stream
    fi
fi
"$tools/gas/as-new" -o worker.o experiments/spu/worker.s
"$tools/binutils/objdump" -dr worker.o >out/worker.asm
grep -q 'elf32-spu' out/worker.asm
if grep -q 'R_SPU' out/worker.asm; then echo 'unresolved SPU relocation'; exit 1; fi
"$tools/binutils/objcopy" -O binary -j .text worker.o image
echo "209b9851c812abda38cd43631e40274143a36be6c7b20ce0fa28570e321707ac  image" | sha256sum -c -
python3 - "${extras[@]}" <<'PY'
import sys
from pathlib import Path
with Path("image.h").open("w") as f:
    for name in ["image",*sys.argv[1:]]:
        key="image" if name=="image" else name+"_image"
        f.write("static const unsigned char "+key+"[]={"+",".join(map(str,Path(name).read_bytes()))+"};\n")
PY
flags=(-std=gnu11 -O2 -Wall -Wextra -Werror -fno-fast-math -ffp-contract=off -m64 -mbig-endian -mabi=elfv1 -mcpu=cell -mtune=cell -mno-altivec -mno-vsx -pthread)
if [[ $kind != probe ]]; then
    mkdir -p build/llama2.c
    cp /work/stage02/ai/build/llama2.c/run.c build/llama2.c/
    python3 toolchain/generate.py class8
fi
if [[ $full == 1 ]]; then
    bash experiments/spu/generation.sh "$phase" "$policy"
elif [[ $kind != probe ]]; then
    python3 - <<'PY'
from pathlib import Path
src=Path('build/llama2.c/run.c').read_text()
# This executable has no terminal input, chat or CLI. Exclude the unused
# upstream chat loop which GCC diagnoses under -Werror.
generated=Path("build/accel/class8/run.c")
text=generated.read_text()
generated.write_text(text[:text.index("void read_stdin(")])
body=src[src.index('void matmul('):src.index('float* forward(')]
Path('original.h').write_text(body.replace('void matmul(', 'void original_matmul(', 1))
PY
    if [[ $kind == dispatch ]]; then flags+=(-DSPU_SCHEDULE=0 -DSPU_DISPATCH_TEST); fi
    flags+=("-DSPU_PHASE=$phase" -O3 -maltivec -fno-tree-vectorize -Wno-unknown-pragmas -Wno-unused-parameter -Wno-sign-compare -Wno-unused-function -Wno-unused-variable -Iexperiments -Isrc -Ibuild/accel/class8)
    powerpc64-linux-gnu-gcc "${flags[@]}" -I. experiments/spu/head.c -lm -o out/controller
else
    powerpc64-linux-gnu-gcc "${flags[@]}" -I. experiments/spu/controller.c -o out/controller
fi
powerpc64-linux-gnu-readelf -h out/controller >out/elf.txt
grep -q 'big endian' out/elf.txt && grep -q PowerPC64 out/elf.txt && grep -q abiv1 out/elf.txt || exit 1
powerpc64-linux-gnu-objdump -d out/controller >out/controller.asm
{
    powerpc64-linux-gnu-gcc --version | sed -n 1p
    "$tools/gas/as-new" --version | sed -n '1p;$p'
    if [[ $full == 1 ]]; then cat out/hybrid.flags; else echo "${flags[@]}"; fi
    (cd "$tools"; sha256sum gas/as-new binutils/objcopy binutils/objdump)
    sha256sum "${extras[@]}" image
} >out/compiler.txt
(cd out; sha256sum * >manifest.sha256)
tar -C out -cf - . >&3
