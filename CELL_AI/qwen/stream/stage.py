#!/usr/bin/env python3
"""Stage private Qwen files. Hash while receiving, avoid a second read for each trial."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
BUILD=ROOT/"build/qstream"
MODES=("seq4","orig4","seq8","seq16")
HEADER="""set -euo pipefail
umask 077
test "$(id -un)" = cell
test "$(uname -m)" = ppc64
exec 9<"$HOME/CELL_AI/bin/cell-chat"
flock -n 9
cd "$HOME/CELL_AI/benchmarks"
test "$(findmnt -n -o SOURCE -T .)" = /dev/cellr1
"""


def ssh(script,*args):
    host=os.environ["CELL_PS3_HOST"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*",host):
        raise ValueError("invalid host")
    return ["ssh","-o","StrictHostKeyChecking=yes","-o","BatchMode=yes","-o","ConnectTimeout=12",
            "-o","ServerAliveInterval=30","cell@"+host,shlex.join(["bash","-c",HEADER+script,"qstream",*args])]


def private(d):
    if not re.fullmatch(r"\.qstream\.[a-zA-Z0-9]{8}",d):
        raise ValueError("bad directory")
    return 'test -O "$1" && test -d "$1" && test ! -L "$1" || exit 1\ncd "$1"\n'


def main():
    p=argparse.ArgumentParser()
    p.add_argument("op",choices=("stage","cleanup"))
    p.add_argument("--directory")
    p.add_argument("--modes",nargs="+",choices=MODES,default=["seq4"])
    a=p.parse_args()
    if a.op=="cleanup":
        d=a.directory or ""
        cmd=private(d)+"""
test "$(pwd -P)" = "$HOME/CELL_AI/benchmarks/$1"
for m in seq4 orig4 seq8 seq16; do
    for ext in weights part verified; do
        f=$m.$ext
        if test -f "$f" && test -O "$f" && test ! -L "$f"; then rm -- "$f"; fi
    done
done
cd ..
rmdir -- "$1"
cat /sys/block/cellr1/stat
"""
        subprocess.run(ssh(cmd,d),check=True)
        return
    meta=json.loads((BUILD/"pack.json").read_text())["modes"]
    size=sum(meta[m]["bytes"] for m in a.modes)
    if size>2**31 or len(set(a.modes))!=len(a.modes):
        raise ValueError("staging budget")
    d=a.directory or subprocess.check_output(ssh("""
test "$(df -k --output=avail . | tail -1)" -gt 5000000
cat /sys/block/cellr1/stat >&2
mktemp -d .qstream.XXXXXXXX
"""),text=True).strip()
    print(d,flush=True)
    for m in a.modes:
        rec=meta[m]
        cmd=private(d)+"""
test ! -e "$2.weights" && test ! -e "$2.part" || exit 1
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 90000
hash=$(tee "$2.part" | sha256sum | cut -d' ' -f1)
test "$hash" = "$3"
test "$(stat -c%s "$2.part")" = "$4"
chmod 400 "$2.part"
mv "$2.part" "$2.weights"
printf '%s %s\n' "$hash" "$(stat -c '%d:%i:%s:%y:%z' "$2.weights")" > "$2.verified"
cat /sys/block/cellr1/stat >&2
"""
        with (BUILD/(m+".weights")).open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=rec["sha256"]:
                raise ValueError("changed local file")
            f.seek(0)
            subprocess.run(ssh(cmd,d,m,rec["sha256"],str(rec["bytes"])),stdin=f,check=True)
        print(m,"verified",file=sys.stderr,flush=True)


if __name__=="__main__":
    main()
