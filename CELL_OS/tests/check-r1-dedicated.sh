#!/bin/bash
# Run the production dispatch with all physical I/O replaced with trace events.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
cat >test <<'SH'
set -eu
fail() { echo "STOP $*"; exit 1; }
SH
sed -e 's@/bin/r1-full@record@g' -e 's@/bin/r1-io@record@g' \
    -e 's@/bin/r1-blockdev@simulate_blockdev@g' "$root/scripts/region1/r1-dedicated" >>test
cat >>test <<'SH'
mode=dedicated; whole=stub; hash=pin; snapshot=test; ro=0; locks=0
record() { echo "OP $1"; [ "$1" != "$bad" ]; }
simulate_blockdev() {
    [ "$2" = /dev/cellr1 ] || exit 1
    case "$1" in
      --setro)
          locks=$((locks+1))
          [ "$bad" != setro ] || return 1
          if [ "$bad" != ignored ] && { [ "$bad" != relock ] || [ "$locks" = 1 ]; }; then ro=1; fi;;
      --setrw)
          record unlock || return 1
          if [ "$bad" != stuck ]; then ro=0; fi;;
      --getro)
          case "$bad" in
            getro) echo "$ro"; return 1;;
            empty) return 0;;
            busybox_be) echo 0;;
            invalid) echo 4294967296;;
            *) echo "$ro";;
          esac;;
      --flushbufs) record flush;;
      *) return 1;;
    esac
}
verify_ext4() { record identity || fail identity; }
verify_bound() { record guards || fail guards; }
snapshot_hash() { record hash || fail hash; }
save_root() { record save || fail save; }
sync() { :; }
e2fsck() { record "fsck$1"; }
resize2fs() { [ "$*" = '-p /dev/cellr1 77552979' ] && record resize; }
tune2fs() { [ "$*" = '-m 1 /dev/cellr1' ] && record tune; }
lock_region
echo LOCKED
dedicated_console
[ "$mode" = root ] && echo BOOT
SH
shell=("$@")
if (( ! ${#shell[@]} )); then shell=(bash); fi
run() { printf '%b' "$1" | bad=${2:-none} "${shell[@]}" test >log; }
no_write() { if grep -Eq '^OP (unlock|begin|resize|commit|undo|save)$|^BOOT' log; then cat log; exit 1; fi; }
for fault in setro ignored getro empty invalid busybox_be; do
    if run 'CHECK\nGROW\nYES\n0\n' "$fault"; then exit 1; fi
    no_write
    if grep -qx LOCKED log; then exit 1; fi
done
grep -Fq 'BLKROGET expected 1, got [0]' log
if run 'CHECK\nGROW\nYES\n0\n' stuck; then exit 1; fi
if grep -Eq '^OP (begin|resize|commit)' log; then exit 1; fi
grep -Fq 'BLKROGET expected 0, got [1]' log
run 'GROW\nYES\n\n0\n'; no_write
run 'CHECK\nGROW\nNO\nGROW\nYES\n0\n'; no_write
run 'CHECK\n0\n'; no_write; grep -q '^CHECK verified' log
run 'VERIFY\n0\n'; no_write; grep -q '^VERIFY passed' log
run 'CHECK\nVERIFY\nGROW\nYES\n0\n'; no_write
for fault in guards ready identity fsck-fn; do
    if run 'VERIFY\n0\n' "$fault"; then exit 1; fi
    no_write
    if grep -q '^VERIFY passed' log; then exit 1; fi
done
run 'UNDO\nYES\n0\n'; no_write
for fault in guards small identity fsck-fn; do
    if run 'CHECK\nGROW\nYES\n0\n' "$fault"; then exit 1; fi
    no_write
done
if run 'CHECK\nGROW\nYES\n' save || grep -q '^OP unlock' log; then exit 1; fi
for fault in begin fsck-fp resize tune flush relock; do
    if run 'CHECK\nGROW\nYES\n0\n' "$fault"; then exit 1; fi
    if grep -Eq '^OP commit|^BOOT|^GROW verified' log; then exit 1; fi
done
run 'CHECK\nGROW\nYES\n1\n'
grep -q '^GROW verified' log; grep -qx BOOT log
test "$(grep '^OP ' log | cut -d' ' -f2 | paste -sd, -)" = 'guards,guards,small,identity,fsck-fn,save,unlock,begin,fsck-fp,resize,tune,flush,identity,fsck-fn,guards,unlock,commit,flush,ready,guards,guards,ready,identity,unlock'
if run '1\n' ready; then exit 1; fi; no_write
run 'UNDO\nUNDO\n'; grep -qx 'OP undo' log
echo 'PASS: CHECK read only, manual confirmation, lock sequence, no commit after faults, boot and recovery'
