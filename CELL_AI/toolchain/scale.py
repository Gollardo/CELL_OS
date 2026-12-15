"""A05-13. Compare 2..5 workers against the pinned six-worker generator."""
import argparse
import re
import context_report
import hybrid
import lab
import report
import spu
import team_blocks

NAMES=("ref","class8","spu2","spu3","spu4","spu5","spu6b")
PIN={"controller":"ea6bc1003c012c8966d08cc4a9fcee87aa8b282d8c3d0312c749d7c34f930e41",
     "replay6":"e3b3f9c2160b5e983876d7dc936b84a7f9ac4cf455763f71ca7a00fbf93a30d0",
     "validate6":"d99ce90f009ba67eb36343e5c7d8d11eefc36a50cd8d0d16e90fb3c0ed57ce41"}


def validate(data):
    check=report.read(lab.ROOT/"benchmarks/accelerator/A05-07/summary.json")
    hybrid.validate(check)
    expected=check["checks"][1]
    if (data["ppe_traces"]!=[hybrid.TRACE]*5 or
            data["checks"]!=[dict(expected,workers=n) for n in range(2,7)]):
        raise ValueError("256-position output mismatch")
    if any(data["before"][k]!=data["after"][k] for k in hybrid.PAGING):
        raise ValueError("paging during validation")


def run(folder,old,ppe,dest,mode,check):
    controller=lab.git("rev-parse","HEAD").decode().strip()
    if lab.git("diff","--name-only","HEAD","--","toolchain"):
        raise ValueError("uncommitted scripts")
    data=hybrid.common(folder,ppe)
    prior=spu.verify(old)
    if (data["build"]["kind"]!="scale" or prior["build"]["kind"]!="split3"
            or any(prior["hashes"][k]!=v for k,v in PIN.items())
            or prior["hashes"]["quick.asm"]!=data["hashes"]["quick.asm"]):
        raise ValueError("incorrect control")
    data.update(previous=prior,experiment=mode)
    def binary(op,n):
        name=op+str(n) if n!=6 or op!="generate" else "controller"
        payload=((old if n==6 else folder)/name).read_bytes()
        if lab.sha(payload)!=(prior if n==6 else data)["hashes"][name]:
            raise ValueError("binary changed")
        return payload
    if mode=="shadow":
        files={f"validate{n}":binary("validate",n) for n in range(2,7)}
        files["ref-256.sha"]=(ppe/"ref-256.sha").read_bytes()
        lab.deploy(files,controller,"shadow",[],dest)
        hybrid.collect(dest,data)
        data["checks"]=[report.read(dest/f"validation{n}.json") for n in range(2,7)]
        data["ppe_traces"]=[(dest/f"ppe{n}.sha").read_text().split()[0] for n in range(2,7)]
        try:
            validate(data)
        except ValueError as exc:
            report.write(dest/"rejected.json",dict(data,status="rejected",reason=str(exc)))
            raise
        report.write(dest/"summary.json",data)
        print("validated",[(v["workers"],v["digest"]) for v in data["checks"]])
        return
    verified=report.read(folder/check/"summary.json")
    validate(verified)
    if any(data[k]!=verified[k] for k in ("hashes","build","ppe","previous")):
        raise ValueError("different builds")
    data.update(validation=verified["id"],checks=verified["checks"])
    ctx=mode=="context"
    keys=("measure","replay.checks","context-ref","context-class8") if ctx else ("measure","class8")
    files={k:(ppe/k).read_bytes() for k in keys}
    hashes=dict(reversed(x.split()) for x in data["ppe"]["hashes"])
    if any(lab.sha(b)!=hashes[k] for k,b in files.items()):
        raise ValueError("bad PPE files")
    for n,name in enumerate(NAMES[2:],2):
        files["context-"+name if ctx else name]=binary("replay" if ctx else "generate",n)
    files["block.check"]=b"repeat complete blocks\n"
    if ctx:
        files["spu.check"]=(data["checks"][0]["digest"]+"\n").encode()
    else:
        files["spu.sha256"]=hybrid.result_manifest()
    lab.deploy(files,controller,"context" if ctx else "hybrid",NAMES[1:] if ctx else [],dest)
    hybrid.collect(dest,data)
    team_blocks.collect(dest,NAMES,ctx,data)
    if ctx:
        context_report.collect(ppe,dest,list(NAMES),data)
    else:
        hybrid.reduce_runs(dest,ppe,data,NAMES)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("shadow","generation","context"))
    p.add_argument("build")
    p.add_argument("--previous",default="split3-v1")
    p.add_argument("--ppe",default="class8-v1")
    p.add_argument("--check",default="A05-13V")
    p.add_argument("--run",required=True)
    p.add_argument("--device",action="store_true",required=True)
    a=p.parse_args()
    for v in (a.build,a.previous,a.ppe,a.check,a.run):
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*",v):
            p.error("invalid ID")
    root=lab.LAB
    run(root/a.build,root/a.previous,root/a.ppe,root/a.build/a.run,a.mode,a.check)
