# Weights go directly from stdin to the anonymous mapping of this process.
export LC_ALL=C
ulimit -c 0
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
check_memory() {
    local kib
    kib=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
    if [[ ! $kib =~ ^[0-9]+$ ]] || ((kib < $1)); then
        printf 'CELL_AI refused upload. MemAvailable %s KiB, need %d KiB\n' "$kib" "$1" >&2
        exit 1
    fi
}
check_memory 125000
test "$(findmnt -n -o FSTYPE -T /tmp)" = tmpfs
tmp=$(mktemp -d /tmp/cell-qstream.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
read -r _ _ reads _ _ _ writes _ < /sys/block/cellr1/stat
errors=$(dmesg --level=emerg,alert,crit,err |wc -l)
head -c "$1" > stream
echo "$2  stream" | sha256sum --quiet -c -
chmod 500 stream
args=()
if [[ ${6:-} == resident ]]; then
    # Stock 192 MiB path, without a window argument or reader thread.
    # Require 10,000 KiB above the standard no-reader minimum.
    check_memory 135000
elif [[ -n ${6:-} ]]; then
    case "$6" in
      192|184|176|184-next|replay|lead-4|lead-6|lead-8|lead-12|warm-touch|warm-will|warm-populate|warm-will-populate|warm-will-touch|recycle-2|recycle-3|recycle-4|recycle-6|recycle-10|pages-0|pages-all|pages-128|pages-256|pages-384|probe-0|probe-all|probe-128|probe-256|probe-384) args+=("$6") ;;
      *) exit 2 ;;
    esac
    check_memory 150000
fi
# The client withholds the weights until the executable and admission checks pass.
printf 'CELL_AI_UPLOAD_READY\n'
timeout -k 5 "$(($3+10))" ./stream - 0 2 0 32 16 "$3" "$4" "$5" "${args[@]}"
test "$(find /spu -mindepth 1 -maxdepth 1 |wc -l)" = 0
test "$errors" = "$(dmesg --level=emerg,alert,crit,err |wc -l)"
read -r _ _ r _ _ _ w _ < /sys/block/cellr1/stat
printf '{"event":"released","read":%d,"write":%d}\n' "$(((r-reads)*512))" "$(((w-writes)*512))"
if [[ $5 == 1 ]]; then tar -cf - steps.logits steps.hidden; fi
