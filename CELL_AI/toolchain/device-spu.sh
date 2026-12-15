#!/bin/bash
set -euo pipefail
umask 077
ulimit -c 0
test "$(id -un)" = cell && test "$(id -u)" != 0 || exit 1
test "$(uname -m)" = ppc64
grep -q 'Cell Broadband Engine' /proc/cpuinfo
grep -q ' /spu spufs ' /proc/mounts
test -w /spu && test -x /spu || exit 1
exec 9<"$HOME/CELL_AI/bin/cell-chat"
flock -n 9
d=$(mktemp -d /tmp/cell-lab.XXXXXXXX)
trap 'rm -rf -- "$d"' EXIT
cd "$d"
tar -xf -
sha256sum --quiet -c check.sha256
uname -smr >host
snapshot() {
    test "$(find /spu -mindepth 1 -maxdepth 1 | wc -l)" = 0
    test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 100000
    awk '/^(pswpin|pswpout|oom_kill) /{print $1,$2}' /proc/vmstat > "$1"
    awk '/^MemAvailable:/{print "available",$2}' /proc/meminfo >> "$1"
    awk 'NR>1 {print $1,$4}' /proc/swaps >> "$1"
    cat /sys/devices/system/spu/spu*/stat >"spu.$1"
    test "$(grep -c '^idle ' "spu.$1")" = 6
}
extra=()
if [[ $1 == head || $1 == tiles || $1 == direct || $1 == mapped || $1 == reuse || $1 == pipeline || $1 == dispatch ]]; then
    model=$HOME/CELL_AI/models/stories15M.be.bin
    tok=$HOME/CELL_AI/models/tokenizer.be.bin
    echo "63a16834ff55f040b0e2733798ac54b342775beeb207ab7f10d048e6bc8ddc0c  $model" | sha256sum --quiet -c -
    echo "ac8ab4280fa625b5a4ef81c9e488ac2ffe3ce250c4438be799cc75d7f62d481c  $tok" | sha256sum --quiet -c -
    snapshot before
    timeout -k 3 45 ./controller "$model" "$tok" > samples.jsonl 2>resource.txt || { cat resource.txt >&2; exit 1; }
    echo "c8c4d642b9f3bce5b0f60e8858ca7116a50b445123344754f2df4bea05753167  ppe.logits" | sha256sum --quiet -c -
    echo "1ae415c45efec7b84a58da3d32dc11a730476b0016c74024eda6e3b91149bc4c  spu.logits" | sha256sum --quiet -c -
    sha256sum ppe.logits spu.logits >output.sha256
    extra=(resource.txt output.sha256 ppe.logits spu.logits)
else
    snapshot before
    timeout -k 3 45 ./controller "$1" "$2" > samples.jsonl
fi
snapshot after
tar -cf - samples.jsonl host before after spu.before spu.after "${extra[@]}"
