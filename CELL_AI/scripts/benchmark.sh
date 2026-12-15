#!/bin/bash
set -euo pipefail
umask 077
cd "$HOME/CELL_AI"
sed -e 's|  cell$|  bin/cell|' -e 's|  \(.*bin\)$|  models/\1|' bin/SHA256SUMS | sha256sum -c -
cd "$HOME/CELL_AI"
test "$(uname -m)" = ppc64
grep -q 'Cell Broadband Engine' /proc/cpuinfo
test "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 100000
dir=$(mktemp -d "$HOME/CELL_AI/benchmarks/run.XXXXXX")
echo "${dir##*/}"
cd "$dir"
uname -smr
grep -E 'MemAvailable:|SwapFree:' /proc/meminfo
cat /proc/swaps
grep -E 'pswpin |pswpout |oom_kill ' /proc/vmstat
"$HOME/CELL_AI/bin/cell" "$HOME/CELL_AI/models/stories15M.be.bin" "$HOME/CELL_AI/models/tokenizer.be.bin" ppe.logits >ppe.txt 2>ppe.json || { cat ppe.json; exit 1; }
cat ppe.txt ppe.json
grep -E 'pswpin |pswpout |oom_kill ' /proc/vmstat
cat /proc/swaps
sha256sum ppe.*
