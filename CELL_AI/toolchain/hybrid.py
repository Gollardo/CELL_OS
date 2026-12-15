"""PS3-only comparison of native SPU heads with the pinned PPE controls."""
import argparse
from datetime import datetime, timezone
import re
import lab
import report
import spu

NAMES=("ref","class8","spu1","spu6")
PIPE_NAMES=("ref","class8","spu6","spu6p")
CONTROL={"controller":"3d87d527ce1075f85901a8f961c527ec045692a5216869268d29658aa3fbf1ec",
         "replay6":"050996ee0224d8f521d53bcca534e38536edf859d081988a2b1dd1c1ab1f9359"}
TRACE="ba977a45e09e0d11ece86beb4205bd04cd8b9bf5e5c3e5a321cb86d5904226ce"
TEXT="b39b60b989f0b62c0169e2b56c5e68b83c8c995dbb0574d66a0802e1ac4c1c97"
PAGING=("oom_kill","pswpin","pswpout")


def validate(s):
    a,b=s["checks"]
    if s.get("build",{}).get("kind") in ("pipelined",*spu.SCHEDULES) and b["digest"]!="e7851ab2e574fa16":
        raise ValueError("projection changed vs A04-01B")
    if s["ppe_traces"]!=[TRACE,TRACE] or a["digest"]!=b["digest"]:
        raise ValueError("PPE trace or SPU fingerprint")
    for n,r in zip((1,6),(a,b)):
        if (r["workers"]!=n or r["positions"]!=256 or r["logits"]!=8192000 or
                r["argmax_errors"] or not 0<=r["mean_abs"]<=r["max_abs"]<=1e-4 or
                r["above_0_0001"] or not 0<=r["different"]<=r["logits"]):
            raise ValueError("incorrect projection or token choice")
    if any(v!=b[k] for k,v in a.items() if k!="workers"):
        raise ValueError("inconsistent SPU reductions")
    if any(s["before"][k]!=s["after"][k] for k in PAGING):
        raise ValueError("paging during validation")


def control(folder,data):
    prior=spu.verify(folder)
    if prior["build"]["kind"]!="hybrid" or any(prior["hashes"][k]!=v for k,v in CONTROL.items()):
        raise ValueError("expected A04-02B and A04-03 control binaries")
    data["previous"]=prior
    return folder


def common(folder,ppe):
    data=spu.verify(folder)
    rev=data["build"]["commit"]
    kind=data["build"]["kind"]
    if kind not in spu.FULL or lab.git("diff","--name-only",rev,"--",*spu.sources(kind)):
        raise ValueError("build changed")
    lab.check_build(ppe,["class8"])
    for f,sha in (("class8","05249f2acd9304fd585cc34693a6e8bd62211404f13987e24807474e44df3c40"),
                  ("measure","42b52ea885b86163c82e623c4a7b28c7dad15ebd971bec200803bd50f06c8beb")):
        if lab.sha((ppe/f).read_bytes())!=sha:
            raise ValueError(f)
    if (ppe/"ref-256.sha").read_text().split()[0]!=TRACE:
        raise ValueError("unverified control")
    data["ppe"]=report.metadata(ppe)
    return data


def collect(dest,data):
    data.update(id=dest.name,utc=datetime.now(timezone.utc).isoformat(),
                controller=(dest/"controller.txt").read_text().strip(),
                environment=(dest/"host.txt").read_text().splitlines())
    for k in ("before","after"):
        data[k]=report.snapshot(dest/k)
        data["spu_"+k]=(dest/("spu."+k)).read_text().splitlines()
        if len(data["spu_"+k])!=6 or any(not v.startswith("idle ") for v in data["spu_"+k]):
            raise ValueError("SPU still active")


def reduce_runs(dest,ppe,data,names=None,startup=False):
    if names is None:
        names=PIPE_NAMES if "previous" in data else NAMES
    stable="class8" if names==NAMES else "spu6" if names==PIPE_NAMES else "spu6p"
    if "spu2" in names:
        stable="spu6b"
    data["roles"]=dict(baseline=names[0],stable=stable,candidate=names[-1] if "spu2" not in names else "spu5")
    data["output_sha256"]={"ppe":spu.PPE.split()[0],"spu":spu.OUTPUT.split()[0],"text":TEXT}
    rounds=20 if startup else 5
    report.verify_residency(dest,names,data,rounds,startup)
    series={}
    failures=[]
    for name in names:
        for mode in (("warm",) if startup else ("cold","warm")):
            batch=[]
            for n in range(1,rounds+1):
                d=dest/f"{n}-{name}-{mode}"
                report.compare(ppe/"reference",d/"ppe")
                row=report.read(d/"ppe.json")
                report.check_metrics(row)
                usage=report.read(d/"usage.json")
                report.check_cache(usage,mode)
                sha=spu.OUTPUT if name.startswith("spu") else spu.PPE
                if (lab.sha((d/"ppe.logits").read_bytes())!=sha.split()[0] or
                        lab.sha((d/"ppe.txt").read_bytes())!=TEXT):
                    raise ValueError("result changed "+d.name)
                b,a=[report.snapshot(d/k) for k in ("before","after")]
                for k,v in b.items():
                    row["start_"+k]=v
                    row["delta_"+k]=a[k]-v
                if any(a[k]!=b[k] for k in PAGING) or (mode=="warm" and usage["major"]):
                    failures.append(d.name)
                row.update(usage)
                batch.append(row)
            series[f"PS3/{name}/{mode}"]=batch
    if failures or data["before"]["oom_kill"]!=data["after"]["oom_kill"]:
        report.write(dest/"rejected.json",dict(data,series=series,status="rejected",reason="paging: "+str(failures)))
        raise ValueError("paging during runs "+str(failures))
    report.store_report(dest,data,series)


def result_manifest():
    # measure always writes ppe.logits, including runs with SPU offload.
    return (spu.OUTPUT.split()[0]+"  ppe.logits\n"+TEXT+"  ppe.txt\n").encode()


def run(folder,ppe,dest,check,context=False,previous="hybrid-v2"):
    data=common(folder,ppe)
    controller=lab.git("rev-parse","HEAD").decode().strip()
    if lab.git("diff","--name-only","HEAD","--","toolchain"):
        raise ValueError("uncommitted controller")
    if data["build"]["kind"]=="scale":
        raise ValueError("use scale.py for 2–6 SPUs")
    if data["build"]["kind"] in spu.SCHEDULES and check is not None:
        raise ValueError("use team.py with both validation runs")
    pipeline=data["build"]["kind"]=="pipelined"
    names=PIPE_NAMES if pipeline else NAMES
    if check is not None and pipeline:
        old=control(lab.LAB/previous,data)
    if context:
        import context_report
        verified=report.read(check/"summary.json")
        validate(verified)
        if pipeline and any(data[k]!=verified[k] for k in ("build","hashes")):
            raise ValueError("different builds")
        for k in ("validate1","validate6","controller","generate1","mapped.asm"):
            if data["hashes"][k]!=verified["hashes"][k]:
                raise ValueError("changed executable "+k)
        if data["ppe"]!=verified["ppe"]:
            raise ValueError("different PPE control")
        data.update(validation=verified["id"],checks=verified["checks"])
        files={k:(ppe/k).read_bytes() for k in ("measure","replay.checks","context-ref","context-class8")}
        if any(lab.sha(b)!=dict(reversed(x.split()) for x in data["ppe"]["hashes"])[k] for k,b in files.items()):
            raise ValueError("PPE context checksum")
        for variant in names[2:]:
            n=1 if variant=="spu1" else 6
            key=f"replay{n}"
            if pipeline and variant=="spu6":
                files["context-spu6"]=(old/key).read_bytes()
                continue
            binary=(folder/key).read_bytes()
            if lab.sha(binary)!=data["hashes"][key]:
                raise ValueError("SPU context checksum")
            files[f"context-{variant}"]=binary
        files["spu.check"]=(data["checks"][0]["digest"]+"\n").encode()
        lab.deploy(files,controller,"context",names[1:],dest)
        collect(dest,data)
        context_report.collect(ppe,dest,list(names),data)
    elif check is None:
        files={f"validate{n}":(folder/f"validate{n}").read_bytes() for n in (1,6)}
        files["ref-256.sha"]=(ppe/"ref-256.sha").read_bytes()
        lab.deploy(files,controller,"shadow",[],dest)
        collect(dest,data)
        data["checks"]=[report.read(dest/f"validation{n}.json") for n in (1,6)]
        data["ppe_traces"]=[(dest/f"ppe{n}.sha").read_text().split()[0] for n in (1,6)]
        try:
            validate(data)
        except ValueError as exc:
            report.write(dest/"rejected.json",dict(data,status="rejected",reason=str(exc)))
            raise
        report.write(dest/"summary.json",data)
        print(data["checks"])
    else:
        verified=report.read(check/"summary.json")
        validate(verified)
        if any(verified[k]!=data[k] for k in ("hashes","build","ppe")):
            raise ValueError("different builds")
        data["validation"]=verified["id"]
        data["checks"]=verified["checks"]
        files={"class8":(ppe/"class8").read_bytes(),"measure":(ppe/"measure").read_bytes(),
               "spu.sha256":result_manifest()}
        files[names[-1]]=(folder/"controller").read_bytes()
        files[names[-2]]=(old/"controller").read_bytes() if pipeline else (folder/"generate1").read_bytes()
        lab.deploy(files,controller,"hybrid",[],dest)
        collect(dest,data)
        reduce_runs(dest,ppe,data)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("build")
    p.add_argument("--ppe",default="class8-v1")
    p.add_argument("--device",action="store_true",required=True)
    p.add_argument("--run",required=True)
    p.add_argument("--validated")
    p.add_argument("--previous",default="hybrid-v2")
    p.add_argument("--context",action="store_true")
    a=p.parse_args()
    if a.context and not a.validated:
        p.error("context needs --validated")
    for v in (a.build,a.ppe,a.run,a.previous,a.validated or "none"):
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*",v):
            p.error("invalid name")
    folder=lab.LAB/a.build
    run(folder,lab.LAB/a.ppe,folder/a.run,folder/a.validated if a.validated else None,a.context,a.previous)
