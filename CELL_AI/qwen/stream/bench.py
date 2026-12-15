"""Short bounded experiments, with a single cumulative cellr1 budget."""
from pathlib import Path
import argparse
import hashlib
import io
import json
import subprocess
import tarfile
import sys

from stage import BUILD,MODES,private,ssh

MiB=1<<20
POLICIES=("sync","pipe","ram")
SCRIPT=Path(__file__).with_name("device.sh").read_text()


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def command(d,mode,policy,budget,steps,read0,write0,live=False):
    private(d)
    m=json.loads((BUILD/"pack.json").read_text())["modes"][mode]
    exe=(BUILD/"stream").read_bytes()
    if digest(exe)+"  stream" not in (BUILD/"stream.compiler").read_text().splitlines():
        raise ValueError("unexpected binary")
    return exe,ssh(SCRIPT,d,mode,m["sha256"],str(MODES.index(mode)),str(POLICIES.index(policy)),
                   str(budget),str(steps),str(read0),str(write0),digest(exe),"live" if live else "bench",str(len(exe)))


def run(d,base,key,mode,policy,sizes,limits=None):
    info=json.loads((BUILD/"pack.json").read_text())["modes"][mode]
    ids=(BUILD/"input.ids").read_text().split()
    if len(ids)!=18 or not all(i.isdigit() for i in ids):
        raise ValueError("input changed")
    queries="".join(f"{len(ids)} {n} "+" ".join(ids)+"\n" for n in sizes).encode()
    worst=info["bytes"] if policy=="ram" else sum(info["bytes"]*n+(n+len(ids)-1)*1792 for n in sizes)
    budget=(worst+MiB-1)//MiB
    steps=sum(sizes)
    if limits:
        budget,steps=limits
    if budget>16384 or steps>32:
        raise ValueError("request too large")
    exe,cmd=command(d,mode,policy,budget,steps,*base)
    dest=BUILD/key
    dest.mkdir()
    package=io.BytesIO()
    with tarfile.open(fileobj=package,mode="w",format=tarfile.USTAR_FORMAT) as tar:
        for name,val in (("stream",exe),("queries",queries)):
            entry=tarfile.TarInfo(name)
            entry.mode=0o600
            entry.size=len(val)
            tar.addfile(entry,io.BytesIO(val))
    print("begin",key,mode,policy,sizes,budget,flush=True)
    (dest/"spec.json").write_text(json.dumps(dict(mode=mode,policy=policy,budget=budget,steps=steps,
        sizes=sizes,base=base,exe=digest(exe),input_sha256=digest(queries),weights=info["sha256"]),indent=2))
    with (dest/"stderr.log").open("wb") as f:
        proc=subprocess.run(cmd,input=package.getvalue(),stdout=subprocess.PIPE,stderr=f)
    if proc.returncode:
        print((dest/"stderr.log").read_text()[-900:],file=sys.stderr)
        raise RuntimeError(f"{key} stopped: {proc.returncode}")
    with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as tar:
        for member in tar:
            if member.isdir() and member.name=="results":
                continue
            if (not member.isfile() or Path(member.name).parent!=Path("results") or
                    Path(member.name).name in ("",".","..") or member.size>24*MiB):
                raise ValueError("unexpected result")
            with (dest/Path(member.name).name).open("xb") as f:
                f.write(tar.extractfile(member).read())
    events=list(map(json.loads,(dest/"events.jsonl").read_text().splitlines()))
    rows=[r for r in events if "step" in r]
    if events[-1]["event"]!="end" or events[-1]["logical"]>budget*MiB:
        raise ValueError("incomplete or over budget")
    if limits:
        if rows or not any(r.get("event")=="denied" for r in events):
            raise ValueError("budget was not enforced")
    else:
        if len(rows)!=steps:
            raise ValueError("unexpected token count")
        for kind,n in (("logits",151936),("hidden",24*896)):
            b=(dest/("steps."+kind)).read_bytes()
            if len(b)!=n*4*steps:
                raise ValueError("vector size")
        m="seq4" if mode=="orig4" else mode
        for i,row in enumerate(rows):
            j=row["step"]
            expected=list(map(json.loads,(BUILD/("native-"+m)/"log").read_text().splitlines()))
            if row["id"]!=[x["id"] for x in expected if "step" in x][j]:
                raise ValueError("different ID")
    print(key,[r["id"] for r in rows],[round(r["seconds"],3) for r in rows],events[-1],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("directory")
    p.add_argument("read0",type=int)
    p.add_argument("write0",type=int)
    p.add_argument("jobs",nargs="+",help="name/mode/policy/steps[,steps]")
    a=p.parse_args()
    for spec in a.jobs:
        key,mode,policy,n=spec.split("/")
        if not key.replace("-","").isalnum() or mode not in MODES or policy not in POLICIES:
            raise ValueError("bad job")
        sizes=[int(x) for x in n.split(",")]
        if not all(1<=n<=5 for n in sizes):
            raise ValueError("unsupported reference length")
        run(a.directory,(a.read0,a.write0),key,mode,policy,sizes,(1,5) if key=="denied" else None)
