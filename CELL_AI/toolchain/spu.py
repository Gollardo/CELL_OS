"""Build the native SPU microbenchmarks, validate delivery and reduce PS3 runs."""
import argparse
import io
import json
from pathlib import Path
import re
import shlex
import tarfile
import lab
import report
from datetime import datetime, timezone

IMAGE="209b9851c812abda38cd43631e40274143a36be6c7b20ce0fa28570e321707ac"
SCHEDULES=("quickstart","split1","split3","split6","split11")
FULL=("hybrid","pipelined","scale",*SCHEDULES)
EXTRA={"quick":"087453f942927e36404313677fb5921ecccdd88a2a7910e747752492c52d0dfd",
       "pipeline":"8cf091da3bf9184466ff5b0d4627593e14fa9143a5975a1a060f72ad4af141fa",
       "reuse":"fd635bf1372d05f2b39246d55eaa8b4ec958141074d401e39250b8e87ae5b818",
       "mapped":"6f18597de711e04c298d6d3474dbb81aa9f81735a876ba71fea80d2d4d87f645",
       "direct":"5e82a09804af2194b8fa701f49deffee3f77347e92f8dd2949ea299062906449",
       "tiles":"f334d499f3f83962c80566679929e217c3f3350dac8dcadd67b9f88a679c9259"}
HEADS={"dispatch":("ref","class8","spu6p64","spu6q64","spu6tail","spu6w11","spu6w6","spu6w3"),
       "pipeline":("ref","class8","spu1","spu6","spu6b64","spu1m64","spu6m64",
                   *(f"spu{n}p64" for n in range(1,7))),
       "reuse":("ref","class8","spu1","spu6","spu6b64","spu1m64","spu6m64",
                *(f"spu{n}r64" for n in range(1,7))),
       "mapped":("ref","class8","spu1","spu6","spu6b64","spu1m64","spu6m64"),
       "direct":("ref","class8","spu1","spu6","spu6b64","spu1d64","spu6d64"),
       "head":("ref","class8","spu1","spu6"),
       "tiles":("ref","class8","spu1","spu6","spu6b1","spu6b4","spu6b16","spu6b64")}
OUTPUT="1ae415c45efec7b84a58da3d32dc11a730476b0016c74024eda6e3b91149bc4c  spu.logits"
PPE="c8c4d642b9f3bce5b0f60e8858ca7116a50b445123344754f2df4bea05753167  ppe.logits"
SOURCES=("experiments","src","scripts","toolchain/generate.py","toolchain/spu.py","toolchain/build-spu.sh",
         "toolchain/binutils-spu.sh","toolchain/device-spu.sh")


def sources(kind):
    return SOURCES+("benchmarks/2026-12-13/run1.json",) if kind in FULL else SOURCES


def build(dest,tools,kind):
    if not re.fullmatch(r"/work/spu-tools\.[A-Za-z0-9]+/build",tools):
        raise ValueError("use binutils-spu.sh output")
    rev=lab.git("rev-parse","HEAD").decode().strip()
    # Recreate the historical PPE wrapper as well as its SPU image.
    if kind=="balanced-control":
        kind="split3"
        rev="f1918bdc0db2f12c67af0e09f7bd47c8b1680dc3"
    if kind=="pipeline-control":
        kind="pipelined"
        rev="6de90d566211ac30c488b7acd70b3233166671d6"
    control=kind=="hybrid-control"
    if control:
        kind="hybrid"
        rev="0f0d8ec7a4abb7654e52cd8f56161cf323baa17b"
    package=lab.git("archive",rev,*sources(kind))
    if control and lab.sha(package)!="552b4f0cb219882f2965fb93ca9a989c01ac5067b45aa75aeb50ee1a6791cc9d":
        raise ValueError("A04 input archive changed")
    cmd='set -eu; cd "$(mktemp -d /work/spu-run.XXXXXXXX)"; tar -xf -; bash toolchain/build-spu.sh '+tools+' '+kind
    lab.receive("cell-builder","docker exec -i cell-ai-stage01 bash -ec "+shlex.quote(cmd),
                package,dest)
    report.write(dest/"source.json",dict(commit=rev,archive=lab.sha(package),kind=kind))
    verify(dest)


def verify(dest):
    source=report.read(dest/"source.json")
    if lab.sha(lab.git("archive",source["commit"],*sources(source["kind"])))!=source["archive"]:
        raise ValueError("source mismatch")
    hashes=dict(reversed(line.split()) for line in (dest/"manifest.sha256").read_text().splitlines())
    for name in ("controller","worker.asm","controller.asm","compiler.txt","elf.txt"):
        if lab.sha((dest/name).read_bytes())!=hashes[name]:
            raise ValueError("build mismatch "+name)
    if source["kind"] in FULL:
        required=("hybrid.flags","generate1","validate1","validate6","mapped.asm",
                  "generate1.asm","validate1.asm","validate6.asm")
        if source["kind"]!="hybrid" or "replay6" in hashes:
            required+=("replay1","replay6","replay1.asm","replay6.asm")
        if source["kind"]=="scale":
            required=("hybrid.flags","mapped.asm","validate6","validate6.asm","replay6","replay6.asm")
            required+=tuple(f"{op}{n}{ext}" for n in range(2,6)
                            for op in ("generate","validate","replay") for ext in ("",".asm"))
        for name in required:
            if lab.sha((dest/name).read_bytes())!=hashes.get(name):
                raise ValueError("unverified "+name)
    tools=(dest/"compiler.txt").read_text().splitlines()
    if source["kind"] in (*SCHEDULES,"dispatch","scale"):
        for name in ("quick","pipeline","mapped"):
            if name+".asm" not in hashes:
                raise ValueError("missing "+name)
    for name in EXTRA:
        if (name==source["kind"] or name+".asm" in hashes or
                (name=="pipeline" and source["kind"]=="pipelined")):
            if (EXTRA[name]+"  "+name not in tools or
                    lab.sha((dest/(name+".asm")).read_bytes())!=hashes.get(name+".asm")):
                raise ValueError("unverified "+name)
    if tools[-1].split()!=[IMAGE,"image"]:
        raise ValueError("unverified local store image")
    return dict(build=source,hashes=hashes,tools=tools)


def verify_dispatch(r):
    name=r["backend"]
    commands={"spu6p64":63,"spu6q64":63,"spu6tail":66,"spu6w11":66,"spu6w6":36,"spu6w3":18}
    if name not in commands:
        if r["commands"] or r["mask"] or any(r["counts"]) or r["start_ns"] or r["echo_ns"]:
            raise ValueError("unexpected PPE exchange")
        return
    counts=[704,704,672,640,640,640] if commands[name]==63 else [667]*4+[666]*2
    if (r["counts"]!=counts or r["mask"]!=63 or r["commands"]!=commands[name]
            or not 0<r["echo_ns"]<r["start_ns"] or r["argmax"]!=r["reference_id"]
            or not 0<=r["mean_abs"]<=r["max_abs"]<=0.0001):
        raise ValueError("unexpected assignment or projection")


def analyze_head(data):
    versions=HEADS[data["mode"]]
    n=len(versions)
    rows=data["samples"]
    rounds=48 if data["mode"]=="dispatch" else max(5,n)
    if data["scope"]!="all" or [(r["round"],r["backend"]) for r in rows]!=[
            (i,versions[(j+i)%n]) for i in range(1,rounds+1) for j in range(n)]:
        raise ValueError("incomplete classifier comparison")
    if data["mode"]!="head":
        if sorted(data["output_hashes"])!=sorted([PPE,OUTPUT]):
            raise ValueError("logits changed vs A03-03")
        for r in rows:
            v=r["backend"]
            if data["mode"]=="dispatch":
                verify_dispatch(r)
                continue
            match=re.fullmatch(r"spu[1-6][bdmrp](\d+)",v)
            width=int(match[1]) if match else 1
            if (r["commands"]!=((4000+width-1)//width if v.startswith("spu") else 0)
                    or r["argmax"]!=r["reference_id"]):
                raise ValueError("bad command count or winner")
    result={}
    for v in versions:
        group=[r for r in rows if r["backend"]==v]
        if min(r["ns"] for r in group)<=0 or (v in versions[:2] and
                any(r["max_abs"] or r["different"] or r["argmax"]!=r["reference_id"] for r in group)):
            raise ValueError("inconsistent time or PPE logits")
        result[v]=report.aggregate([dict(ms=r["ns"]/1e6,gflops=2*32000*288/r["ns"],
                                          max_abs=r["max_abs"],mean_abs=r["mean_abs"],
                                          different=r["different"]) for r in group])
    for v,s in result.items():
        s["speedup_vs_class8"]=result["class8"]["ms"]["median"]/s["ms"]["median"]
    if data["mode"]=="dispatch":
        for v in versions[2:]:
            group=[r for r in rows if r["backend"]==v]
            result[v].update(report.aggregate([dict(start_ms=r["start_ns"]/1e6,
                                                    echo_us=r["echo_ns"]/1e3) for r in group]))
        return result
    if data["mode"]!="head":
        times={v:[r["ns"] for r in rows if r["backend"]==v] for v in versions}
        for v in versions[4:]:
            a,b=times["spu6"],times[v]
            result[v]["vs_spu6"]=dict(speedup=result["spu6"]["ms"]["median"]/result[v]["ms"]["median"],
                                        wins=sum(y<x for x,y in zip(a,b)),
                                        overlap=max(a)>=min(b) and max(b)>=min(a))
    return result


def compare_head(dest,data):
    import math
    import struct
    resource=(dest/"resource.txt").read_text()
    data["peak_kib"]=int(resource.split()[-2])
    if data.get("mode")=="direct":
        pack=re.search(r"^Packed 36864000 bytes in ([0-9]+) ns$",resource,re.M)
        if not pack or not int(pack[1]):
            raise ValueError("missing packing cost")
        data["packing_ns"]=int(pack[1])
        data["packing_bytes"]=36864000
    data["input_hashes"]=(lab.ROOT/"scripts/target.sha256").read_text().splitlines()[1:]
    data["output_hashes"]=(dest/"output.sha256").read_text().splitlines()
    arrays=[]
    for name in ("ppe.logits","spu.logits"):
        content=(dest/name).read_bytes()
        if lab.sha(content)+"  "+name not in data["output_hashes"]:
            raise ValueError(name)
        arrays.append(struct.unpack(">32000f",content))
    a,b=arrays
    if not all(math.isfinite(x) for values in arrays for x in values):
        raise ValueError("nonfinite")
    diffs=[abs(x-y) for x,y in zip(a,b)]
    for r in data["samples"]:
        spu=r["backend"].startswith("spu")
        active=b if spu else a
        if (r["reference_id"]!=a.index(max(a)) or r["argmax"]!=active.index(max(active)) or
                r["different"]!=(sum(x>0 for x in diffs) if spu else 0) or
                not math.isclose(r["mean_abs"],sum(diffs)/len(a) if spu else 0) or
                not math.isclose(r["max_abs"],max(diffs) if spu else 0)):
            raise ValueError("device result mismatch")


def analyze(data):
    mode,scope=data["mode"],data["scope"]
    limit=6 if scope=="all" else 1
    rows=data["samples"]
    if mode in HEADS:
        if any(data["before"][k]!=data["after"][k] for k in ("pswpin","pswpout","oom_kill")):
            raise ValueError("paging or OOM")
        return analyze_head(data)
    if [(r["round"],r["n"]) for r in rows]!=[(i+1,1+(i+j)%limit)
            for i in range(5) for j in range(limit)]:
        raise ValueError("incomplete or unordered samples")
    if any(data["before"][k]!=data["after"][k] for k in ("pswpin","pswpout","oom_kill")):
        raise ValueError("paging or OOM")
    series={}
    for r in rows:
        n=r["n"]
        if not (0<r["mask"]<64 and bin(r["mask"]).count("1")==n and r["echoes"]==128):
            raise ValueError("missing distinct physical SPUs or mailbox replies")
        if min(r[k] for k in ("setup_ns","ready_ns","echo_ns","close_ns","peak_kib"))<=0:
            raise ValueError("invalid counters")
        m=dict(setup_us=r["setup_ns"]/1000,ready_us=r["ready_ns"]/1000,
               roundtrip_us=r["echo_ns"]/128000,close_us=r["close_ns"]/1000,
               peak_kib=r["peak_kib"])
        if mode=="dma":
            if r["batch"]!=256 or min(r["batch_ns"],r["single_ns"])<=0:
                raise ValueError("incomplete DMA test")
            # Sum logical work across workers. Timing includes the command and acknowledgement.
            m.update(single_us=r["single_ns"]/1000,batch_us=r["batch_ns"]/1000,
                     gflops=n*256*8*288*2/r["batch_ns"],
                     requested_GBs=n*256*(10368+128)/r["batch_ns"])
        elif any(r[k] for k in ("batch","single_ns","batch_ns")):
            raise ValueError("mailbox-only test executed DMA")
        series.setdefault(str(n),[]).append(m)
    result={k:report.aggregate(v) for k,v in sorted(series.items())}
    if mode=="dma":
        for key,row in result.items():
            row["speedup"]=row["gflops"]["median"]/result["1"]["gflops"]["median"]
            row["efficiency"]=row["speedup"]/int(key)
    return result


def measure(folder,dest,mode,scope):
    data=verify(folder)
    if data["build"]["kind"]!=(mode if mode in HEADS else "probe") or (mode in HEADS and scope!="all"):
        raise ValueError("wrong binary or scope")
    rev=data["build"]["commit"]
    if lab.git("diff","--name-only",rev,"--",*SOURCES):
        raise ValueError("SPU code changed after build")
    payload=io.BytesIO()
    with tarfile.open(fileobj=payload,mode="w") as archive:
        for name,value in (("controller",(folder/"controller").read_bytes()),
                           ("check.sha256",(data["hashes"]["controller"]+"  controller\n").encode())):
            t=tarfile.TarInfo(name)
            t.mode,t.size=0o700,len(value)
            archive.addfile(t,io.BytesIO(value))
    script=(lab.ROOT/"toolchain/device-spu.sh").read_text()
    lab.receive(lab.device_host(),shlex.join(["bash","-ec",script,"cell-spu",mode,scope]),
                payload.getvalue(),dest)
    summarize(dest,data,mode,scope)


def summarize(dest,data,mode,scope):
    data.update(id=dest.name,mode=mode,scope=scope,analysis=lab.git("rev-parse","HEAD").decode().strip(),
                utc=datetime.now(timezone.utc).isoformat(),
                host=(dest/"host").read_text().strip(),
                samples=[json.loads(line) for line in (dest/"samples.jsonl").read_text().splitlines()])
    for k in ("before","after"):
        data[k]=report.snapshot(dest/k)
        data["spu_"+k]=(dest/("spu."+k)).read_text().splitlines()
    try:
        if mode in HEADS:
            compare_head(dest,data)
        data["stats"]=analyze(data)
    except ValueError as e:
        report.write(dest/"rejected.json",dict(data,reason=str(e)))
        raise
    report.write(dest/"summary.json",data)
    for k,v in data["stats"].items():
        if mode in HEADS:
            print(k,round(v["ms"]["median"],4),v.get("vs_spu6",""))
        else:
            print(k,{m:float(format(d["median"] if isinstance(d,dict) else d,".7g")) for m,d in v.items()})


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=("build","mail","dma",*HEADS))
    p.add_argument("name")
    p.add_argument("--tools")
    p.add_argument("--kind",choices=("probe","hybrid-control","pipeline-control","balanced-control",*FULL,*HEADS),default="probe")
    p.add_argument("--device",action="store_true")
    p.add_argument("--scope",choices=("single","all"))
    p.add_argument("--run")
    a=p.parse_args()
    for name in (a.name,a.run or "none"):
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*",name):
            p.error("invalid ID")
    root=lab.LAB/a.name
    if a.action=="build" and a.tools:
        build(root,a.tools,a.kind)
    elif a.action!="build" and a.device and a.run and a.scope:
        measure(root,root/a.run,a.action,a.scope)
    else:
        p.error("build needs --tools, device tests need --device --run --scope")
