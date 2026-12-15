# Invoked via stage.ssh after user, mount and exclusive lock checks.
# Args: directory, mode, digest, selector, policy, budget MiB, steps,
# device start counters, executable digest, scope ("bench" or "live").
export LC_ALL=C
ulimit -c 0
test -O "$1" && test -d "$1" && test ! -L "$1" || exit 1
mode=$2
case "$mode" in seq4|orig4|seq8|seq16) ;; *) exit 2 ;; esac
model=$PWD/$1/$mode.weights
test -O "$model" && test -f "$model" && test ! -L "$model" || exit 1
test "$(<"$1/$mode.verified")" = "$3 $(stat -c '%d:%i:%s:%y:%z' "$model")"
test "$(find /spu -mindepth 1 -maxdepth 1 |wc -l)" = 0
test "$(grep -h '^idle ' /sys/devices/system/spu/spu*/stat |wc -l)" = 6
for t in /sys/class/hwmon/hwmon*/temp*_input; do
    [[ -f ${t%_input}_label && $(<"${t%/*}/name") == ps3sm ]] || continue
    case "$( <"${t%_input}_label")" in
        CELL) export CELL_TEMP=$t ;;
        RSX) export RSX_TEMP=$t ;;
    esac
done
: "${CELL_TEMP:?}" "${RSX_TEMP:?}"
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -ge 100000
tmp=$(mktemp -d /tmp/cell-qstream.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
read -r _ _ reads _ _ _ writes _ < /sys/block/cellr1/stat
if [[ ${11} == bench ]]; then
    # Reserve the complete logical run plus slack for readahead and system traffic.
    (( reads >= $8 && writes >= $9 ))
    left=$((16384-(reads-$8+2047)/2048))
    write_left=$((2176-(writes-$9+2047)/2048))
    (( left >= $6+8 && write_left >= 8 ))
    (( left <= $6+32 )) || left=$(($6+32))
    (( write_left <= 32 )) || write_left=32
    mkdir results
    tar -xf - --no-same-owner stream queries
    echo "${10}  stream" | sha256sum --quiet -c -
    chmod 500 stream
    cat /sys/block/cellr1/stat > results/start.disk
    cat /sys/devices/system/spu/spu*/stat > results/start.spu
    dmesg --level=emerg,alert,crit,err |wc -l > results/start.errors
    timeout 600 ./stream "$model" "$4" "$5" "$6" "$left" "$write_left" 540 "$7" 1 < queries |
        tee results/events.jsonl >&2
    mv steps.logits steps.hidden results/
    cat /sys/block/cellr1/stat > results/end.disk
    cat /sys/devices/system/spu/spu*/stat > results/end.spu
    dmesg --level=emerg,alert,crit,err |wc -l > results/end.errors
    cmp results/start.errors results/end.errors
    test "$(find /spu -mindepth 1 -maxdepth 1 |wc -l)" = 0
    tar -cf - results
else
    test "${11}" = live && test "$mode" = seq4 && test "$5" = 2 || exit 2
    # Inbox contains the binary and then whitespace-delimited requests.
    head -c "${12}" > stream
    echo "${10}  stream" | sha256sum --quiet -c -
    chmod 500 stream
    timeout "$(($8+10))" ./stream "$model" 0 2 251 288 32 "$8" "$7" 0
fi
