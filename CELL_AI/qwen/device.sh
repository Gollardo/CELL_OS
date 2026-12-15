#!/bin/bash
# Called over SSH with one private directory of weights, one rotated trial.
set -euo pipefail
export LC_ALL=C
umask 077
ulimit -c 0
test "$(id -un)" = cell && test "$(id -u)" != 0 || exit 1
test "$(uname -m)" = ppc64
grep -q 'Cell Broadband Engine' /proc/cpuinfo
[[ $1 =~ ^\.qwen\.[a-zA-Z0-9]{8}$ ]]
[[ $2 =~ ^[1-5]$ && $3 =~ ^([1-9]|[12][0-9]|3[0-2])$ ]]
model=$HOME/CELL_AI/benchmarks/$1/model.safetensors
test -O "$model" && test -f "$model" && test ! -L "$model" || exit 1
exec 9<"$HOME/CELL_AI/bin/cell-chat"
flock -n 9
test "$(df -Pk /tmp | awk 'END {print $4}')" -gt 78000
private=$(mktemp -d /tmp/cell-qwen.XXXXXXXX)
trap 'rm -rf -- "$private"' EXIT
cd "$private"
case "${4:-baseline}" in
    baseline) modes=(scalar optimized spu) ;;
    expand) modes=(spu expanded) ;;
    ask-scalar|ask-optimized|ask-spu|ask-expanded) modes=("${4#ask-}") ;;
    *) exit 2 ;;
esac
tar -xf - --no-same-owner "${modes[@]}" input.ids manifest.sha256
sha256sum --quiet -c manifest.sha256
echo "f9523886352217ded3aeeef552b381af79d568c6d49a4b9e423288cea56b0a44  $model" | sha256sum --quiet -c -
mkdir results
uname -smr > results/host
getconf PAGE_SIZE >> results/host
snapshot() {
    awk '/^(pswpin|pswpout|oom_kill) /{print $1,$2}' /proc/vmstat
    awk 'NR>1 {print $1,$4}' /proc/swaps
    awk '/^MemAvailable:/{print "available",$2}' /proc/meminfo
    awk '{print "zram_physical_bytes",$3}' /sys/block/zram0/mm_stat
    local h label t
    for h in /sys/class/hwmon/hwmon*/temp*_input; do
        [[ -r $h && -r ${h%_input}_label ]] || continue
        # Registered hwmon attributes can return ENODATA when polling
        # is disabled. Neither enable polling nor invent a temperature.
        [[ -r ${h%/*}/name && $(<"${h%/*}/name") == ps3sm ]] || continue
        read -r label <"${h%_input}_label" || continue
        if [[ $label == CELL || $label == RSX ]]; then
            if read -r t 2>/dev/null <"$h" && [[ $t =~ ^[0-9]+$ ]]; then
                echo "${label}_mC $t"
            fi
        fi
    done
    return 0
}
ready() {
    test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 100000
    test "$(awk '/^oom_kill /{print $2}' /proc/vmstat)" = "$oom"
}
oom=$(awk '/^oom_kill /{print $2}' /proc/vmstat)

idle_spus() {
    grep -q ' /spu spufs ' /proc/mounts
    test -w /spu && test -x /spu || exit 1
    test "$(find /spu -mindepth 1 -maxdepth 1 | wc -l)" = 0
    test "$(grep -h '^idle ' /sys/devices/system/spu/spu*/stat |wc -l)" = 6
}

capture() {
    snapshot > "$1"
    cat /sys/devices/system/spu/spu*/stat >"$1.spu"
    awk '$3 ~ /^(ps3d[a-z]|cellr1)$/ {print $3,$6,$10}' /proc/diskstats >"$1.disk"
    dmesg --level=emerg,alert,crit,err | wc -l >"$1.errors"
}
n=${#modes[@]}
for ((i=0;i<n;i++)); do
    m=${modes[(i+$2-1)%n]}
    ready
    idle_spus
    if [[ $n != 1 ]]; then echo "start round $2 $m" >&2; fi
    capture "results/$m.before"
    if [[ $n == 1 ]]; then
        timeout 900 "./$m" "$model" input.ids "$3"
    else
        timeout 900 "./$m" "$model" input.ids "$3" | tee "results/$m.jsonl" >&2
    fi
    capture "results/$m.after"
    mv steps.logits "results/$m.logits"
    mv steps.hidden "results/$m.hidden"
    ready
    idle_spus
    cmp "results/$m.before.errors" "results/$m.after.errors"
done
if [[ $n != 1 ]]; then tar -cf - results; fi
