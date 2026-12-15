#!/bin/bash
# From an isolated directory containing the pinned layout and model_index.h
set -euo pipefail
export LC_ALL=C
bash qwen/build.sh "$1" baseline > base.log
cc=powerpc64-linux-gnu-gcc
flags=(-std=gnu11 -O3 -Wall -Wextra -Werror -Wno-unused-function -ffp-contract=off -fno-fast-math
       -fno-tree-vectorize -mcpu=cell -mtune=cell -m64 -mbig-endian -mabi=elfv1 -mno-vsx -Iexperiments -I.
       -maltivec -pthread -DOPT -DOFFLOAD -DUNPACK_VMX -DCELL_STREAM)
if [[ ${2:-disk} == live ]]; then flags+=(-DCELL_UPLINK); fi
check_instructions() {
    if grep -E '[[:space:]](lxv|stxv|lxs|stxs|xx|xv|xs|mfvs|mtvs)[[:alnum:].]*[[:space:]]' "$1"; then exit 1; fi
}
case "${3:-standard}" in
    standard) ;;
    quad|quad-all|packed|packed-all|packed-keeper|packed-scan|packed-lead|packed-warm|packed-recycle|packed-meter|packed-multi|packed-wire|packed-prefix|packed-rsx|packed-rsx-control|packed-rank)
        if [[ $3 == quad ]]; then flags+=(-DCELL_QUAD=1); else flags+=(-DCELL_QUAD=2); fi
        if [[ $3 == packed* ]]; then
            [[ ${2:-} == live ]] || exit 2
            if [[ $3 == packed ]]; then flags+=(-DCELL_PACKED=1); else flags+=(-DCELL_PACKED=2); fi
        fi
        case $3 in
            packed-keeper) flags+=(-DCELL_KEEPER) ;;
            packed-scan) flags+=(-DCELL_KEEPER -DCELL_SCAN) ;;
            packed-prefix) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM -DCELL_RECYCLE -DCELL_METER -DCELL_PREFIX) ;;
            packed-rank) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM -DCELL_RECYCLE -DCELL_METER -DCELL_MULTI -DCELL_RANK -DCELL_RSX_STATS) ;;
            packed-wire) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM -DCELL_RECYCLE -DCELL_METER -DCELL_MULTI -DCELL_WIRETRACE) ;;
            packed-multi) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM -DCELL_RECYCLE -DCELL_METER -DCELL_MULTI) ;;
            packed-rsx-control) flags+=(-DCELL_KEEPER -DCELL_METER -DCELL_RSX_STATS) ;;
            packed-rsx) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM -DCELL_RECYCLE -DCELL_METER -DCELL_RSX_STATS) ;;
            packed-meter) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM -DCELL_RECYCLE -DCELL_METER) ;;
            packed-recycle) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM -DCELL_RECYCLE) ;;
            packed-warm) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD -DCELL_WARM) ;;
            packed-lead) flags+=(-DCELL_KEEPER -DCELL_SCAN -DCELL_LEAD) ;;
        esac
        if [[ $3 == packed-rsx || $3 == packed-rsx-control || $3 == packed-rank ]]; then
            "$cc" "${flags[@]}" -static tests/rsx.c -o test_rsx
            qemu-ppc64 -cpu POWER7 test_rsx >&2
        fi
        if [[ $3 == packed-prefix ]]; then
            "$cc" "${flags[@]}" -static tests/prefix.c -o test_prefix
            qemu-ppc64 -cpu POWER7 test_prefix >&2
        fi
        if [[ $3 == packed-rank ]]; then
            "$cc" "${flags[@]}" -static tests/rank.c -o test_rank
            qemu-ppc64 -cpu POWER7 test_rank >&2
        fi
        if [[ $3 == packed-multi || $3 == packed-wire || $3 == packed-rank ]]; then
            "$cc" "${flags[@]}" -static tests/lanes.c -o test_lanes
            qemu-ppc64 -cpu POWER7 test_lanes >&2
        fi
        bash -euo pipefail qwen/stream/quad_build.sh "$1" "$3"
        "$cc" "${flags[@]}" tests/quad.c -lm -o test_quad
        powerpc64-linux-gnu-readelf -h test_quad | grep -q 'abiv1'
        powerpc64-linux-gnu-objdump -d test_quad > test_quad.asm
        check_instructions test_quad.asm
        sha256sum test_quad > test_quad.sha256
        ;;
    scalar|shared|tile|tile-reg)
        case "$3" in scalar) batch=1 ;; shared) batch=2 ;; tile) batch=3 ;; tile-reg) batch=4 ;; esac
        flags+=("-DCELL_BATCH=$batch")
        "$cc" "${flags[@]}" -static tests/prefill.c -o test_prefill
        qemu-ppc64 -cpu POWER7 test_prefill >&2
        ;;
    *) exit 2 ;;
esac
"$cc" "${flags[@]}" qwen/main.c -lm -o stream
powerpc64-linux-gnu-readelf -h stream > stream.elf
for field in 'big endian' PowerPC64 abiv1; do grep -q "$field" stream.elf; done
powerpc64-linux-gnu-objdump -d stream > stream.asm
check_instructions stream.asm
grep -qw vperm stream.asm && grep -qw vmaddfp stream.asm || exit 1
{
    sed -n '1,3p' compiler.txt
    echo "${flags[@]}"
    sha256sum stream image quick_image model_index.h layout.h qwen/main.c qwen/classify.s qwen/spu_head.h qwen/stream/*.h qwen/stream/*.inc experiments/{smt,vmx4}.h
} | tee stream.compiler
