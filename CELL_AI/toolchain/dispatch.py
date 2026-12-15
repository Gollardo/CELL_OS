"""Measure barrier round trips and matched QKV triplets outside inference."""
import io
import json
from pathlib import Path
import shlex
import sys
import tarfile
import lab
import report


def build(dest):
    rev=lab.git("rev-parse","HEAD").decode().strip()
    package=lab.git("archive",rev,"experiments")
    script="""set -euo pipefail
cd "$(mktemp -d /work/dispatch.XXXXXXXX)"
tar -xf -
powerpc64-linux-gnu-gcc -std=gnu11 -O3 -ffp-contract=off -fno-fast-math -fno-tree-vectorize -m64 -mbig-endian -mabi=elfv1 -mcpu=cell -mtune=cell -mno-altivec -mno-vsx -pthread experiments/dispatch.c -o dispatch
powerpc64-linux-gnu-objdump -d dispatch > dispatch.asm
/work/qemu-ppc64-cell -cpu 970 -L /work/rootfs ./dispatch smoke > smoke
test "$(wc -l < smoke)" -eq 3
sha256sum dispatch > dispatch.sha256
tar -cf - dispatch dispatch.asm dispatch.sha256"""
    lab.receive("cell-builder","docker exec -i cell-ai-stage01 bash -ec "+shlex.quote(script),package,dest)
    (dest/"commit").write_text(rev)


def measure(dest):
    data=(dest/"dispatch").read_bytes()
    checks=(dest/"dispatch.sha256").read_bytes()
    if lab.sha(data)!=checks.decode().split()[0]:
        raise ValueError("binary changed")
    payload=io.BytesIO()
    with tarfile.open(fileobj=payload,mode="w") as a:
        for name,value in (("dispatch",data),("dispatch.sha256",checks)):
            f=tarfile.TarInfo(name)
            f.size,f.mode=len(value),0o700
            a.addfile(f,io.BytesIO(value))
    command="""set -euo pipefail
umask 077
ulimit -c 0
test "$(id -un)" = cell
test "$(uname -m)" = ppc64
grep -q 'Cell Broadband Engine' /proc/cpuinfo
exec 9<"$HOME/CELL_AI/bin/cell-chat"
flock -n 9
d=$(mktemp -d /tmp/cell-lab.XXXXXXXX)
trap 'rm -rf -- "$d"' EXIT
cd "$d"
tar -xf -
sha256sum --quiet -c dispatch.sha256
test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 100000
uname -smr > host
grep -E '^(pswpin|pswpout|oom_kill) ' /proc/vmstat > before
timeout 90 ./dispatch > samples.jsonl
grep -E '^(pswpin|pswpout|oom_kill) ' /proc/vmstat > after
tar -cf - samples.jsonl host before after"""
    lab.receive("cell@cell-ai.local","bash -ec "+shlex.quote(command),payload.getvalue(),dest/"ps3")
    summarize(dest)


def summarize(dest):
    d=dest/"ps3"
    raw=[json.loads(line) for line in (d/"samples.jsonl").read_text().splitlines()]
    stats={}
    for mode in ("empty","separate","grouped"):
        rows=[r for r in raw if r["mode"]==mode]
        if [r["round"] for r in rows]!=list(range(1,7)):
            raise ValueError("incomplete sample")
        if any(r["count"]!=(2924 if mode=="empty" else 408) or r["seconds"]<=0 for r in rows):
            raise ValueError("bad duration")
        stats[mode]=report.stats([r["seconds"]*1e6/r["count"] for r in rows])
    result=dict(id="A02-04D",commit=(dest/"commit").read_text().strip(),
                binary=(dest/"dispatch.sha256").read_text().split()[0],
                kernel=(d/"host").read_text().strip(),before=report.snapshot(d/"before"),
                after=report.snapshot(d/"after"),samples=raw,microseconds=stats)
    if result["after"]["oom_kill"]!=result["before"]["oom_kill"]:
        raise ValueError("OOM")
    report.write(dest/"summary.json",result)
    print(stats)


if __name__=="__main__":
    if len(sys.argv)!=3 or sys.argv[1] not in ("build","--device","summarize") or not sys.argv[2].isalnum():
        raise SystemExit("dispatch.py build|--device|summarize ID")
    {"build":build,"--device":measure,"summarize":summarize}[sys.argv[1]](lab.LAB/sys.argv[2])
