#!/bin/bash
# Called in the CELL container in a disposable /work directory.
set -euo pipefail
export LC_ALL=C
exec 3>&1
exec 1>&2
mkdir -p build/llama2.c dist out
cache=/work/stage02/ai
cp "$cache/build/stories15M.bin" build/
cp "$cache"/build/llama2.c/{run.c,tokenizer.bin} build/llama2.c/
cp "$cache"/dist/{stories15M,tokenizer}.be.bin dist/
bash scripts/build.sh
(cd dist && sha256sum -c ../scripts/target.sha256)
mode=$1
if [[ $mode = full ]]; then
    bash tests/verify.sh
else
    build/reference build/stories15M.bin build/llama2.c/tokenizer.bin \
        build/reference.logits >build/reference.txt 2>build/reference.json
fi
shift
echo '6517a103dea5ef89246b391e5af532f9805611fceb4fd8645b32056cd2817113  build/reference.logits
b39b60b989f0b62c0169e2b56c5e68b83c8c995dbb0574d66a0802e1ac4c1c97  build/reference.txt' | sha256sum -c -
cp build/reference{,.json,.txt,.logits} out/
cp dist/cell out/ref
common=(-std=gnu11 -O3 -ffp-contract=off -fno-fast-math -fno-tree-vectorize -Wno-unknown-pragmas -Iexperiments -Isrc -Ibuild/accel)
ppe=(-m64 -mbig-endian -mabi=elfv1 -mcpu=cell -mtune=cell -mno-vsx -mno-altivec)
cc=powerpc64-linux-gnu-gcc
mkdir -p build/accel
python3 - <<'PY'
import json
ids=json.load(open("build/reference.json"))["ids"]
assert len(ids)==64
open("build/accel/sequence.h","w").write("static const int sequence[64]={"+",".join(map(str,ids))+"};\n")
PY
{
    gcc --version | head -1
    "$cc" --version | head -1
    powerpc64-linux-gnu-ld --version | head -1
    echo "$cc ${common[*]} ${ppe[*]}"
    /work/qemu-ppc64-cell --version | head -1
} >out/compiler.txt
"$cc" "${common[@]}" "${ppe[@]}" experiments/measure.c -o out/measure
"$cc" "${common[@]}" "${ppe[@]}" -maltivec experiments/micro.c -lm -pthread -o out/micro
qemu=(/work/qemu-ppc64-cell -cpu 970 -L /work/rootfs)
le=(build/stories15M.bin build/llama2.c/tokenizer.bin)
be=(dist/stories15M.be.bin dist/tokenizer.be.bin)
gcc "${common[@]}" -pthread tests/projections.c -o build/projections
build/projections
"$cc" "${common[@]}" "${ppe[@]}" -pthread tests/projections.c -o build/projections-be
"${qemu[@]}" build/projections-be
for variant in ref profile "$@"; do
    python3 toolchain/generate.py "$variant"
    opts=("${common[@]}" "-Ibuild/accel/$variant")
    target=("${ppe[@]}")
    case "$variant" in
        smt|qkv|vmx|prefetch|stages|values|scores|class8) opts+=(-pthread) ;;
    esac
    if [[ $variant =~ ^(vmx|prefetch|stages|values|scores|class8)$ ]]; then
        target+=(-maltivec)
        guard=()
        if [[ $variant == prefetch ]]; then guard=(-DCELL_PREFETCH); fi
        "$cc" "${opts[@]}" "${target[@]}" "${guard[@]}" tests/vmx.c -o build/vmx-check
        "${qemu[@]}" build/vmx-check
    fi
    checks=()
    if [[ $variant == values || $variant == scores || $variant == class8 ]]; then checks+=(values); fi
    if [[ $variant == scores || $variant == class8 ]]; then checks+=(scores); fi
    if [[ $variant == class8 ]]; then checks+=(class8); fi
    for test in "${checks[@]}"; do
        gcc "${opts[@]}" "tests/$test.c" -lm -o "build/$test-native"
        "build/$test-native"
        "$cc" "${opts[@]}" "${target[@]}" "tests/$test.c" -lm -o "build/$test-be"
        "${qemu[@]}" "build/$test-be"
    done
    echo "$variant ${opts[*]} ${target[*]}" >>out/options.txt
    if [[ $variant == ref ]]; then
        cp build/reference build/native-ref
    else
        "$cc" "${opts[@]}" "${target[@]}" src/cell.c -lm -o "out/$variant"
        gcc "${opts[@]}" src/cell.c -lm -o "build/native-$variant"
    fi
    for i in 1 2 3 4 5; do
        p="out/native-$variant-$i"
        "build/native-$variant" "${le[@]}" "$p.logits" >"$p.txt" 2>"$p.json"
        cmp "$p.txt" build/reference.txt
        cmp "$p.logits" build/reference.logits
        python3 -c 'import json,sys; a,b=[json.load(open(f)) for f in sys.argv[1:]]; assert a["ids"]==b["ids"] and not b["nonfinite"]' build/reference.json "$p.json"
        if [[ $variant = profile ]]; then mv profile.json "$p.stages"; fi
    done
    # In quick mode reuse previous generation checks only for byte-identical ELFs.
    if [[ $mode == quick && $variant == profile ]]; then
        echo '97edd3b4a302f66a28b91a471715b583698284d048b17f05539778b4e5abe4cd  out/profile' | sha256sum -c -
    elif [[ $mode == quick && $variant == rows4 ]]; then
        echo '7fb72c27fb03155c098cdda08bc6df46194d5470d276b5633b5f7d397a352fe6  out/rows4' | sha256sum -c -
    elif [[ $mode == quick && $variant == smt ]]; then
        echo '7cffafa9ae18b612731b19718df9a971dd67c3fb014f667525c79b0d8ad148ec  out/smt' | sha256sum -c -
    elif [[ $mode == quick && $variant == qkv ]]; then
        echo '920da8d78e16d6f4375009847c79557302bd36f54fac900fc33361a4b06e79a5  out/qkv' | sha256sum -c -
    elif [[ $mode == quick && $variant == vmx ]]; then
        echo '7c90a8734d1205949126a650d05571e68d48124691cc9a3cc7e7c80269c472bf  out/vmx' | sha256sum -c -
    elif [[ $mode == quick && $variant == prefetch ]]; then
        echo '312d15a87834fb2dccb99d021108fe53a099abaef15d941cea84dc4bd8a109f5  out/prefetch' | sha256sum -c -
    elif [[ $mode == quick && $variant == values ]]; then
        echo 'e61d26d8977a666858b02c9f5c1fd454281ac1c5e03c954727d95afee888ef74  out/values' | sha256sum -c -
    elif [[ $mode == quick && $variant == stages ]]; then
        echo '666753857ed045a6b672abc304e40c7b39a4b99fc31eca58951da73c602b46d3  out/stages' | sha256sum -c -
    elif [[ $mode == quick && $variant == scores ]]; then
        echo 'd3b035132a26fa1a3321c12c7a66aa9a128763e0fc172cb96b56f4a195e43c97  out/scores' | sha256sum -c -
    elif [[ $variant != ref ]]; then
        "${qemu[@]}" "out/$variant" "${be[@]}" build/test.logits >build/test.txt 2>build/test.json
        python3 tests/compare.py build/reference build/test
        cp build/test.json "out/qemu-$variant.json"
        if [[ $variant = profile ]]; then mv profile.json out/qemu-profile.stages; fi
    fi
    if [[ $variant != profile ]]; then
        "$cc" "${opts[@]}" "${target[@]}" experiments/trace.c -lm -o "out/trace-$variant"
        gcc "${opts[@]}" experiments/trace.c -lm -o "build/trace-$variant"
        for steps in 0 256; do
            "build/trace-$variant" "${le[@]}" "$steps" | sha256sum > "out/$variant-$steps.sha"
        done
        cmp out/ref-256.sha "out/$variant-256.sha"
        "$cc" "${opts[@]}" "${target[@]}" experiments/context.c -lm -o "out/context-$variant"
        if [[ $variant == ref ]]; then
            gcc "${opts[@]}" experiments/context.c -lm -o build/context-native
            build/context-native "${le[@]}" out/replay.checks 2>build/context-native.json
        fi
        "${qemu[@]}" "out/trace-$variant" "${be[@]}" 0 | sha256sum | cmp - out/ref-0.sha
    fi
done
for name in ref profile measure micro trace-* context-* "$@"; do
    for bin in out/$name; do
        powerpc64-linux-gnu-readelf -h "$bin" >build/header
        grep -q 'big endian' build/header && grep -q 'PowerPC64' build/header && grep -q 'abiv1' build/header || exit 1
        powerpc64-linux-gnu-objdump -d "$bin" >"$bin.asm"
    done
done
if [[ -f out/prefetch.asm ]]; then
    # Default objdump aliases the TH=0 form to dcbtct. Require the raw form.
    for bin in out/prefetch out/trace-prefetch; do
        powerpc64-linux-gnu-objdump -M raw -d "$bin" >build/prefetch.raw
        grep -Eq '[[:space:]]dcbt[[:space:]]+0,r[0-9]+,0$' build/prefetch.raw
    done
fi
if [[ -f out/vmx.asm ]]; then
    for op in vmaddfp vaddfp vmrghw vmrglw; do grep -q "$op" out/vmx.asm; done
fi
grep -q 'vmaddfp' out/micro.asm
grep -q 'vaddfp' out/micro.asm
(cd out && sha256sum ref profile measure micro trace-* context-* replay.checks "$@" | grep -v '\.asm$' > manifest.sha256)
tar -C out -cf - . >&3
