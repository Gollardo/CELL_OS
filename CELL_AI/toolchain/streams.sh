#!/bin/bash
# Single isolated A01-04 diagnostic. Run from the repository root.
set -euo pipefail
out=build/accelerator/streams
mkdir -p "$out"
ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=12)
if [[ $1 == build ]]; then
    ssh "${ssh_opts[@]}" cell-builder 'docker exec -i cell-ai-stage01 bash -ec '"'"'
        set -o pipefail
        cd "$(mktemp -d /work/streams.XXXXXXXX)"
        cat > streams.c
        powerpc64-linux-gnu-gcc -std=gnu11 -O3 -m64 -mbig-endian -mabi=elfv1 -mcpu=cell -mtune=cell -mno-vsx -maltivec -fno-tree-vectorize streams.c -o streams
        powerpc64-linux-gnu-objdump -d streams > streams.asm
        /work/qemu-ppc64-cell -cpu 970 -L /work/rootfs ./streams > smoke
        test "$(wc -l < smoke)" -eq 12
        sha256sum streams.c streams > streams.sha256
        tar -cf - streams streams.asm streams.sha256
    '"'"'' < experiments/streams.c | tar -xf - -C "$out"
    cp experiments/streams.c "$out"
    (cd "$out"; shasum -a 256 -c streams.sha256)
elif [[ $1 == --device ]]; then
    cd "$out"
    shasum -a 256 -c streams.sha256
    test ! -e results.jsonl
    COPYFILE_DISABLE=1 tar --no-xattrs -cf - streams streams.c streams.sha256 |
        ssh "${ssh_opts[@]}" cell@cell-ai.local 'bash -ec '"'"'
        umask 077
        ulimit -c 0
        test "$(id -un)" = cell
        test "$(uname -m)" = ppc64
        exec 9<"$HOME/CELL_AI/bin/cell-chat"
        flock -n 9
        d=$(mktemp -d /tmp/cell-lab.XXXXXXXX)
        trap "rm -rf -- $d" EXIT
        cd "$d"
        tar -xf -
        sha256sum --quiet -c streams.sha256
        test "$(awk "/^MemAvailable:/{print \$2}" /proc/meminfo)" -gt 100000
        uname -smr >&2
        grep -E "^(pswpin|pswpout|oom_kill) " /proc/vmstat >&2
        timeout 40 ./streams
        grep -E "^(pswpin|pswpout|oom_kill) " /proc/vmstat >&2
        '"'"'' > results.part
    test "$(wc -l < results.part)" -eq 12
    mv results.part results.jsonl
else
    exit 2
fi
