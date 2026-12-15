#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
echo manifest >SHA256SUMS
sha256sum SHA256SUMS | cut -d' ' -f1 >pin
cat >console <<'SH'
set -eu
mode=$1
fail() { echo "STOP: $*"; exit 1; }
SH
sed -n '/^read -r pinned_kit /,/^    verify_member metadata.sha256/{ /verify_member metadata.sha256/!p; }' \
    "$root/scripts/region1/init" | sed 's@/cell-r1.reference@pin@g' >>console
printf '%s\n' '    echo "MODE $mode"' '    echo "RUN $op"' '    break' 'done' 'fi' >>console
shell=("$@")
if (( ! ${#shell[@]} )); then shell=(bash); fi
run() { printf '%b' "$1" | "${shell[@]}" console "${2:-maint}" > log; }
run 'CHECK\n'; grep -qx 'RUN compare' log
for spec in TEST:test DEPLOY:deploy RESTORE:restore BOOT:check-root; do
    cmd=${spec%:*}; mode=maint; [[ $cmd != BOOT ]] || mode=root
    run "$cmd\nOFF\n" "$mode"; ! grep -q '^RUN ' log || exit 1
    run "$cmd\nYES\n" "$mode"; grep -qx "RUN ${spec#*:}" log
done
if run 'CHECK invalid\n'; then exit 1; fi
run '1\n' menu; grep -qx 'RUN check-root' log; grep -qx 'MODE root' log
run '2\nCHECK\n' menu; grep -qx 'RUN compare' log; grep -qx 'MODE maint' log
for spec in TEST:test DEPLOY:deploy RESTORE:restore; do
    cmd=${spec%:*}
    run "$cmd\nYES\n0\n" menu; ! grep -q '^RUN ' log || exit 1
    run "2\n$cmd\nOFF\n" menu; ! grep -q '^RUN ' log || exit 1
    run "2\n$cmd\nYES\n" menu; grep -qx "RUN ${spec#*:}" log
done
run '\nBOOT\nYES\n0\n' menu; ! grep -q '^RUN ' log || exit 1
if run '1 YES\n' menu || run '' menu; then exit 1; fi
echo changed >> SHA256SUMS
if run '1\n' menu; then exit 1; fi
grep -q 'Mac kit SHA-256 mismatch' log
if run 'TEST\nYES\n'; then exit 1; fi
grep -q 'Mac kit SHA-256 mismatch' log
echo 'PASS: explicit menu choice, short CHECK, separate write confirmations, full digest mismatch blocked'
