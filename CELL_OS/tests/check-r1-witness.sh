#!/bin/bash
# Exercise the exact initramfs shell function with a simulated read-only HDD.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
sed -n '/^witness() {$/,/^}$/p' "$root/scripts/region1/init" |
    sed -e 's@/bin/r1-io@./reader@g' -e 's@/cell-r1.maint-reference@./maint-reference@g' > witness.sh
cat >reader <<'SH'
#!/bin/sh
case "$1" in
    guards|outer) [ "$1" = "$EXPECTED_SET" ] || exit 2; exit "$GUARD_STATUS" ;;
    vflash) printf example; exit "$READ_STATUS" ;;
    *) exit 2 ;;
esac
SH
chmod +x reader
cat >check.sh <<'SH'
set -eu
. ./witness.sh
whole=/unused
mode=${1:-root}
witness
SH
expected=$(printf example | sha256sum)
printf '%s\n' "${expected%% *}" > vflash.sha256
# The builder supplies the exact target BusyBox and QEMU as positional arguments.
# For a native smoke run use bash and a sha256sum on PATH.
shell=("$@")
if (( ! ${#shell[@]} )); then shell=(bash); fi
export GUARD_STATUS=0 READ_STATUS=0 EXPECTED_SET=guards
"${shell[@]}" check.sh
guard_set=outer EXPECTED_SET=outer "${shell[@]}" check.sh dedicated
if guard_set=outer EXPECTED_SET=outer GUARD_STATUS=5 "${shell[@]}" check.sh dedicated >log 2>&1; then exit 1; fi
grep -Fq 'boundary check failed (status 5)' log
READ_STATUS=7; if "${shell[@]}" check.sh >log 2>&1; then exit 1; fi
grep -Fq 'VFLASH read/hash failed (status 7)' log
READ_STATUS=0; GUARD_STATUS=5; if "${shell[@]}" check.sh >log 2>&1; then exit 1; fi
grep -Fq 'boundary check failed (status 5)' log
GUARD_STATUS=0; printf '%064d\n' 0 > vflash.sha256
if "${shell[@]}" check.sh >log 2>&1; then exit 1; fi
grep -Fq 'VFLASH differs from Mac reference' log
printf '%s\n' "${expected%% *}" > maint-reference
"${shell[@]}" check.sh maint
cp vflash.sha256 maint-reference
printf '%s\n' "${expected%% *}" > vflash.sha256
if "${shell[@]}" check.sh maint >log 2>&1; then exit 1; fi
grep -Fq 'VFLASH differs from Mac reference' log
rm maint-reference
if "${shell[@]}" check.sh maint >log 2>&1; then exit 1; fi
"${shell[@]}" check.sh root
echo 'PASS: HDD guards, failed stream with matching partial digest, VFLASH mismatch and success'
