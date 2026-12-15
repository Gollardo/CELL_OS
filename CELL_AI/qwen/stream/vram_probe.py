"""Bounded synthetic ps3vram locality probe. No model or raw device access."""
import argparse
import io
import json
from pathlib import Path
import re
import subprocess as sp
import tarfile
import local_build as lb

HERE=Path(__file__).resolve().parent
OUT=lb.ROOT/"build/q802"
SOURCE=("vram_probe.c","guard.h","meter.h","keeper.h","rsx.h")
FLAGS=("-std=gnu11 -O3 -Wall -Wextra -Werror -Wno-unused-function -ffp-contract=off "
       "-fno-fast-math -fno-tree-vectorize -mcpu=cell -mtune=cell -m64 -mbig-endian "
       "-mabi=elfv1 -mno-vsx -maltivec")
OUTPUT=("probe","compiler.txt","probe.asm","probe.elf")
SCRIPT="""
umask 077
tar -xf - --no-same-owner
cc=powerpc64-linux-gnu-gcc
"$cc" $1 -static vram_probe.c -o check
qemu-ppc64 -cpu POWER7 check --check-geometry >&2
"$cc" $1 vram_probe.c -o probe
powerpc64-linux-gnu-objdump -d probe > probe.asm
powerpc64-linux-gnu-readelf -h probe > probe.elf
{
  "$cc" --version | head -1
  powerpc64-linux-gnu-as --version | head -1
  echo "$1"
  sha256sum probe vram_probe.c guard.h meter.h keeper.h rsx.h
} > compiler.txt
tar -cf - probe compiler.txt probe.asm probe.elf
"""


def sources():
    files={}
    for name in SOURCE:
        path=HERE/name
        if not path.is_file() or path.resolve()!=path or path.stat().st_size>65536:
            raise ValueError("unexpected source")
        files[name]=path.read_bytes()
    return files


def verify(result,files):
    binary=result["probe"]
    if not binary.startswith(b"\x7fELF\x02\x02") or not all(
            t in result["probe.elf"] for t in (b"PowerPC64",b"big endian",b"abiv1")):
        raise ValueError("expected big-endian ppc64 ELFv1")
    if re.search(rb"\s(lxv|stxv|lxs|stxs|xx|xv|xs|mfvs|mtvs)[a-z0-9.]*\s",result["probe.asm"]):
        raise ValueError("unexpected vector instruction")
    manifest=result["compiler.txt"].decode().splitlines()
    expected=[lb.sha(v)+"  "+k for k,v in dict(probe=binary,**files).items()]
    if manifest[2]!=FLAGS or manifest[3:]!=expected:
        raise ValueError("changed build inputs or artifact")
    return lb.sha(binary)


def build():
    files=sources()
    cmd=lb.isolated_command()+["bash","-euo","pipefail","-c",SCRIPT,"build",FLAGS]
    raw=sp.check_output(cmd,input=lb.package(files),timeout=120)
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:") as tar:
        if tar.getnames()!=list(OUTPUT) or any(not f.isfile() or not 1<=f.size<=2<<20 for f in tar):
            raise ValueError("unexpected artifact list")
        result={n:tar.extractfile(n).read() for n in OUTPUT}
    digest=verify(result,files)
    if OUT.resolve()!=OUT:
        raise ValueError("unexpected build path")
    OUT.mkdir(exist_ok=True,parents=True)
    for k,v in result.items():
        dest=OUT/k
        if dest.exists() and dest.read_bytes()!=v:
            raise FileExistsError("preserve previous build")
    for k,v in result.items():
        dest=OUT/k
        if not dest.exists():
            with dest.open("xb") as file:
                file.write(v)
    print("verified",digest)


def run():
    from quad_test import run_tmpfs
    files=sources()
    result={n:(OUT/n).read_bytes() for n in OUTPUT}
    digest=verify(result,files)
    dest=OUT/"events.json"
    if dest.exists():
        raise FileExistsError("preserve previous session")
    events=run_tmpfs(result["probe"],digest)
    with dest.open("x") as f:
        json.dump(events,f,indent=2,allow_nan=False)
        f.write("\n")
    print(events[0],events[-2:])


if __name__=="__main__":
    p=argparse.ArgumentParser()
    op=p.add_mutually_exclusive_group(required=True)
    op.add_argument("--build",action="store_true",help="offline local Docker build")
    op.add_argument("--run",action="store_true",help="one 16 MiB probe on PS3, 30 s guard")
    if p.parse_args().build:
        build()
    else:
        run()
