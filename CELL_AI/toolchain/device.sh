#!/bin/bash
# Run only as the owner's unprivileged user, in a fresh private tmpfs directory.
set -euo pipefail
export LC_ALL=C
umask 077
ulimit -c 0
base=$HOME/CELL_AI
test "$(id -un)" = cell && test "$(id -u)" != 0 || exit 1
test "$(uname -m)" = ppc64
grep -q 'Cell Broadband Engine' /proc/cpuinfo
exec 9<"$base/bin/cell-chat"
flock -n 9
sha256sum --quiet -c package.sha256
(cd "$base"; sha256sum --quiet -c "$OLDPWD/target.sha256")
mkdir results
here=$PWD
out=$PWD/results
model=$base/models/stories15M.be.bin
tok=$base/models/tokenizer.be.bin
{
    uname -smr
    cat /etc/debian_version
    grep -E '^(processor|cpu|clock|timebase|platform)' /proc/cpuinfo
    grep -E '^MemTotal:' /proc/meminfo
    getconf PAGE_SIZE
    cat /sys/devices/system/cpu/online
    ls /sys/bus/event_source/devices
    grep ' spufs ' /proc/mounts
    sha256sum "$base/bin/cell" "$model" "$tok" | awk '{print $1}'
} > "$out/host.txt"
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
printf '%s\n' "$$" >&2
snapshot >"$out/before"
cat /sys/devices/system/spu/spu*/stat >"$out/spu.before"
ready
mode=$1
shift
idle_spus() {
    grep -q ' /spu spufs ' /proc/mounts
    test -w /spu && test -x /spu || exit 1
    test "$(find /spu -mindepth 1 -maxdepth 1 | wc -l)" = 0
    test "$(grep -h '^idle ' /sys/devices/system/spu/spu*/stat |wc -l)" = 6
}
rounds=5
case "$mode" in
    shadow)
        idle_spus
        counts=(1 6)
        if [[ -f validate2 ]]; then counts=(2 3 4 5 6); fi
        for n in "${counts[@]}"; do
            echo "checking 256 positions on $n SPU" >&2
            ready
            timeout 120 "./validate$n" "$model" "$tok" 256 2>"$out/validation$n.json" |
                sha256sum >"$out/ppe$n.sha" || { cat "$out/validation$n.json" >&2; exit 1; }
            cmp "$out/ppe$n.sha" ref-256.sha
            idle_spus
        done
        rounds=0
        ;;
    hybrid)
        idle_spus
        variants=(ref class8 spu1 spu6)
        if [[ -f spu2 ]]; then
            variants=(ref class8 spu2 spu3 spu4 spu5 spu6b)
        elif [[ -f spu6b ]]; then
            variants=(ref class8 spu6p spu6q spu6b)
        elif [[ -f spu6p ]]; then
            variants=(ref class8 spu6 spu6p)
        fi
        if [[ ${1:-} == startup ]]; then
            test -x spu6p && test -x spu6q || exit 1
            rounds=20
            variants=(spu6p spu6q)
            caches=(warm)
        else
            caches=(cold warm)
        fi
        ;;
    once)
        variants=("$1")
        caches=(warm)
        rounds=1
        ;;
    profile)
        timeout 150 ./micro >"$out/micro.jsonl"
        # Microbenchmarks can evict both inputs. Prime them outside the timers.
        (cd "$base"; sha256sum --quiet -c "$here/target.sha256")
        variants=(profile)
        caches=(warm)
        ;;
    context)
        if [[ -f spu.check ]]; then idle_spus; fi
        if [[ -f ./trace-stages ]]; then
            echo "trace stages" >&2
            timeout 180 ./trace-stages "$model" "$tok" 256 | sha256sum >"$out/stages.sha"
            cmp "$out/stages.sha" ref-256.sha
        fi
        variants=(ref "$@")
        caches=(warm)
        ;;
    baseline|compare)
        variants=(ref "$@")
        caches=(cold warm)
        for v in "${variants[@]}"; do
            ready
            echo "trace $v" >&2
            timeout 180 "./trace-$v" "$model" "$tok" 256 | sha256sum >"$out/$v.sha"
            cmp "$out/$v.sha" ref-256.sha
        done
        ;;
    *) exit 2 ;;
esac
# Optional complete-round retries for controlled team experiments. No times
# are read when deciding whether to repeat a block.
retries=0
for ((r=1;r<=rounds;r++)); do
    if [[ -f block.check ]]; then
        snapshot >"$out/$r.start"
        fault=0
    fi
    for ((i=0;i<${#variants[@]};++i)); do
        variant=${variants[(i+r-1)%${#variants[@]}]}
        exe="$here/$variant"
        if [[ $variant == ref ]]; then exe=$base/bin/cell; fi
        if [[ $mode == context ]]; then
            exe="$here/context-$variant"
            # Re-read both inputs outside all timers. measure still verifies
            # residency with mincore immediately before every exec.
            ready
            (cd "$base"; sha256sum --quiet -c "$here/target.sha256")
        fi
        for cache in "${caches[@]}"; do
            ready
            # A cold run can leave only part of the model resident. Touch
            # both inputs for every hybrid variant before the warm timer.
            # The independent mincore check in measure is still mandatory.
            if [[ $mode == hybrid && $cache == warm ]]; then
                cat "$model" "$tok" >/dev/null
            fi
            dir="$out/$r-$variant-$cache"
            echo "${dir##*/}" >&2
            mkdir "$dir"
            cd "$dir"
            snapshot >before
            timeout 90 "$here/measure" "$cache" "$exe" "$model" "$tok" ppe.logits \
                >ppe.txt 2>ppe.json || { cat ppe.json >&2; exit 1; }
            snapshot >after
            if [[ $mode == context ]]; then
                if [[ $variant == spu[1-6] || $variant == spu6p || $variant == spu6q || $variant == spu6b ]]; then
                    tail -n 1 ppe.logits | cmp "$here/spu.check" -
                    idle_spus
                else
                    cmp "$here/replay.checks" ppe.logits
                fi
            elif [[ $mode == hybrid && $variant == spu* ]]; then
                sha256sum --quiet -c "$here/spu.sha256"
                idle_spus
            else
                sha256sum --quiet -c "$here/correct.sha256"
            fi
            if [[ -f $here/block.check ]]; then
                # Match measure.c's flat JSON by key. Only residency and
                # page-fault counters enter this decision, never timing.
                if ! awk -F '[:,]' -v mode="$cache" '
                    { for (j=1;j<NF;j+=2) {
                        key=$j
                        gsub(/[^a-z_]/,"",key)
                        v[key]=$(j+1)+0
                    }}
                    END {
                        if (v["model_pages"]<=0 || v["tokenizer_pages"]<=0) exit 1
                        if (mode=="warm")
                            exit (v["model_hot"]!=v["model_pages"] || v["tokenizer_hot"]!=v["tokenizer_pages"] || v["major"]!=0)
                        exit (v["model_hot"]!=0 || v["tokenizer_hot"]!=0)
                    }' usage.json; then fault=1; fi
                # Every vector was SHA checked above. Keep one exact copy per
                # arithmetic backend in tmpfs instead of 50 identical vectors.
                if [[ $mode == hybrid ]]; then
                    target=ppe
                    if [[ $variant == spu* ]]; then target=spu; fi
                    if [[ -f $out/$target.vector ]]; then cmp ppe.logits "$out/$target.vector"; fi
                    mv ppe.logits "$out/$target.vector"
                fi
            fi
            cd "$here"
        done
    done
    if [[ -f block.check ]]; then
        snapshot >"$out/$r.end"
        if ! cmp -s <(grep -E '^pswp(in|out) ' "$out/$r.start") <(grep -E '^pswp(in|out) ' "$out/$r.end"); then
            fault=1
        fi
        if (( fault )); then
            retries=$((retries+1))
            echo "rejected block $r, attempt $retries" >&2
            rejected="$out/retry-$retries"
            mkdir "$rejected"
            mv "$out/$r-"* "$out/$r.start" "$out/$r.end" "$rejected/"
            if ((retries>=5)); then break; fi
            r=$((r-1))
        fi
    fi
done
ready
snapshot >"$out/after"
cat /sys/devices/system/spu/spu*/stat >"$out/spu.after"
tar -C "$out" -cf - .
