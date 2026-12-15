#!/bin/bash
# Called inside build-spu.sh before trimming the private upstream source.
set -euo pipefail
python3 - <<'PY'
from pathlib import Path
import json
ids=json.load(open("benchmarks/2026-12-13/run1.json"))["ids"]
assert len(ids)==64
Path("build/accel/sequence.h").write_text("static const int sequence[64]={"+",".join(map(str,ids))+"};\n")
def sub(text,key,value):
    if text.count(key)!=1:
        raise ValueError(key)
    return text.replace(key,value)
source=Path("build/accel/class8/run.c").read_text()
site="classifier8(s->logits, x, w->wcls, p->dim, p->vocab_size);"
source=sub(source,site,site.replace("classifier8","offload"))
source=sub(source,"float* forward(","static void offload(float *,float *,float *,int,int);\nfloat* forward(")
Path("build/accel/class8/run.c").write_text(source)
for name,path in [("generate","src/cell.c"),("validate","experiments/trace.c"),("replay","experiments/context.c")]:
    code=Path(path).read_text()
    code=sub(code,'#include "model.h"','#include "spu/offload.h"')
    at="load_model(&t, argv[1]);"
    if name=="replay":
        at="load_model(&t,argv[1]);"
        code="#define SPU_REPLAY\n"+code
        # Continue FNV across all four windows for comparison with the
        # independent shadow run. The timer never includes this checksum.
        code=sub(code,"uint64_t sum=UINT64_C(14695981039346656037);",
                 "uint64_t sum=window?sums[window-1]:UINT64_C(14695981039346656037);")
    code=sub(code,at,at+" begin_offload(&t);")
    at="putchar('\\n');" if name=="generate" else "free_tokenizer(&tok);"
    code=sub(code,at,"end_offload(); "+at)
    Path(name+".c").write_text(code)
PY
args=(-std=gnu11 -O3 -ffp-contract=off -fno-fast-math -fno-tree-vectorize -Wno-unknown-pragmas -Iexperiments -Isrc -Ibuild/accel -Ibuild/accel/class8 -I. -pthread -m64 -mbig-endian -mabi=elfv1 -mcpu=cell -mtune=cell -mno-vsx -maltivec -DSPU_PHASE="${1:-6}")
if [[ -n ${2:-} ]]; then args+=("-DSPU_SCHEDULE=$2"); fi
counts=(1 6)
if [[ ${2:-} == 255 ]]; then counts=(2 3 4 5 6); fi
for n in "${counts[@]}"; do
    for name in generate validate replay; do
        out=$name$n
        if [[ $out == generate6 ]]; then out=controller; fi
        powerpc64-linux-gnu-gcc "${args[@]}" -DSPU_COUNT="$n" "$name.c" -lm -o "out/$out"
        echo "$out ${args[@]} -DSPU_COUNT=$n" >>out/hybrid.flags
        if [[ $out != controller ]]; then
            powerpc64-linux-gnu-objdump -d "out/$out" >"out/$out.asm"
        fi
    done
done
