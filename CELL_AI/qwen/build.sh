#!/bin/bash
# In a private build directory containing model_index.h and input.ids.
# Usage: bash qwen/build.sh /path/to/binutils-spu/build
set -euo pipefail
export LC_ALL=C
tools=$1
for pair in 'image experiments/spu/worker.s' 'quick_image qwen/classify.s'; do
    read -r name src <<<"$pair"
    "$tools/gas/as-new" -o "$name.o" "$src"
    "$tools/binutils/objdump" -dr "$name.o" > "$name.asm"
    grep -q elf32-spu "$name.asm"
    if grep -q R_SPU "$name.asm"; then exit 1; fi
    "$tools/binutils/objcopy" -O binary -j .text "$name.o" "$name"
done
sha256sum -c - <<'HASH'
209b9851c812abda38cd43631e40274143a36be6c7b20ce0fa28570e321707ac  image
69e63ff2a9e52e63fd135982ca9108166bcb2b596c51242308eb971336b5445f  quick_image
HASH
python3 - <<'PY'
from pathlib import Path
with open("image.h","w") as header:
    for name in ("image","quick_image"):
        data=",".join(map(str,Path(name).read_bytes()))
        print("static const unsigned char "+name+"[]={"+data+"};",file=header)
PY
cc=powerpc64-linux-gnu-gcc
flags=(-std=gnu11 -O3 -Wall -Wextra -Werror -Wno-unused-function -ffp-contract=off -fno-fast-math
       -fno-tree-vectorize -mcpu=cell -mtune=cell -m64 -mbig-endian -mabi=elfv1 -mno-vsx -Iexperiments -I.)
{
    "$cc" --version | sed -n 1p
    "$tools/gas/as-new" --version | sed -n '1p;$p'
    echo "${flags[@]}"
    sha256sum image quick_image model_index.h qwen/main.c qwen/classify.s qwen/spu_head.h
} > compiler.txt
case "${2:-baseline}" in
    baseline) modes=(scalar optimized spu) ;;
    expand)
        modes=(spu expanded)
        "$cc" "${flags[@]}" -maltivec -static qwen/test_expand.c -o test_expand
        qemu-ppc64 -cpu POWER7 test_expand
        sha256sum qwen/expand.h qwen/test_expand.c >> compiler.txt ;;
    *) exit 2 ;;
esac
for mode in "${modes[@]}"; do
    extra=(-mno-altivec)
    if [[ $mode != scalar ]]; then extra=(-maltivec -pthread -DOPT); fi
    if [[ $mode == spu || $mode == expanded ]]; then extra+=(-DOFFLOAD); fi
    if [[ $mode == expanded ]]; then extra+=(-DUNPACK_VMX); fi
    echo "$mode ${extra[*]}" >> compiler.txt
    "$cc" "${flags[@]}" "${extra[@]}" qwen/main.c -lm -o "$mode"
    powerpc64-linux-gnu-readelf -h "$mode" > "$mode.elf"
    for field in 'big endian' PowerPC64 abiv1; do grep -q "$field" "$mode.elf"; done
    powerpc64-linux-gnu-objdump -d "$mode" > "$mode.asm"
    if [[ $mode == scalar ]]; then
        if grep -qw vmaddfp "$mode.asm"; then exit 1; fi
    else
        grep -qw vmaddfp "$mode.asm"
    fi
done
sha256sum "${modes[@]}" input.ids > manifest.sha256
cat compiler.txt manifest.sha256
