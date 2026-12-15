"""Run the pinned A05 pipeline, short startup and a validated balanced schedule."""
import argparse
import re
import context_report
import team_blocks
import hybrid
import lab
import report
import spu

NAMES=("ref","class8","spu6p","spu6q","spu6b")
PIN={"controller":"abed9f7b9e41589b9b3dc41772fcee89bd85d7207a5fc3b5ba27d75da9ea8e68",
     "replay6":"3598cc0d21530e9149cabbf501136c2a210965bc656edf415d35375572f3a844"}


def verified(folder,check,ppe):
    data=hybrid.common(folder,ppe)
    shadow=report.read(folder/check/"summary.json")
    hybrid.validate(shadow)
    if any(shadow[k]!=data[k] for k in ("build","hashes","ppe")):
        raise ValueError("unmatched shadow validation")
    data.update(validation=shadow["id"],checks=shadow["checks"])
    return data


def run(mode,folder,quick,previous,ppe,check,first,dest,blocks=False):
    controller=lab.git("rev-parse","HEAD").decode().strip()
    if lab.git("diff","--name-only","HEAD","--","toolchain"):
        raise ValueError("uncommitted controller")
    data=verified(folder,check,ppe)
    short=verified(quick,first,ppe)
    old=spu.verify(previous)
    if (data["build"]["kind"] not in spu.SCHEDULES[1:] or short["build"]["kind"]!="quickstart"
            or old["build"]["kind"]!="pipelined" or any(old["hashes"][k]!=v for k,v in PIN.items())
            or data["checks"]!=short["checks"] or data["hashes"]["quick.asm"]!=short["hashes"]["quick.asm"]
            or data["hashes"]["pipeline.asm"]!=old["hashes"]["pipeline.asm"]):
        raise ValueError("unmatched controls")
    data.update(previous=old,quick=short,experiment=mode)
    context=mode=="context"
    startup=mode=="startup"
    names=NAMES[2:4] if startup else NAMES
    ppe_files=("measure","replay.checks","context-ref","context-class8") if context else ("measure","class8")
    files={k:(ppe/k).read_bytes() for k in ppe_files}
    hashes=dict(reversed(x.split()) for x in data["ppe"]["hashes"])
    if any(lab.sha(b)!=hashes[k] for k,b in files.items()):
        raise ValueError("PPE control checksum")
    for key,src,meta in zip(NAMES[2:],(previous,quick,folder),(old,short,data)):
        if key not in names:
            continue
        file="replay6" if context else "controller"
        binary=(src/file).read_bytes()
        if lab.sha(binary)!=meta["hashes"][file]:
            raise ValueError("SPU executable checksum")
        files["context-"+key if context else key]=binary
    if blocks:
        if startup:
            raise ValueError("fixed startup series")
        files["block.check"]=b"repeat whole round on paging\n"
    if context:
        files["spu.check"]=(data["checks"][0]["digest"]+"\n").encode()
        lab.deploy(files,controller,"context",names[1:],dest)
        hybrid.collect(dest,data)
        if blocks:
            team_blocks.collect(dest,names,context,data)
        context_report.collect(ppe,dest,list(names),data)
    else:
        files["spu.sha256"]=hybrid.result_manifest()
        lab.deploy(files,controller,"hybrid",["startup"] if startup else [],dest)
        hybrid.collect(dest,data)
        if blocks:
            team_blocks.collect(dest,names,context,data)
        hybrid.reduce_runs(dest,ppe,data,names,startup)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("generation","context","startup"))
    p.add_argument("build")
    p.add_argument("--blocks",action="store_true",help="repeat complete rounds affected by paging")
    p.add_argument("--device",action="store_true",required=True)
    p.add_argument("--run",required=True)
    p.add_argument("--ppe",default="class8-v1")
    p.add_argument("--previous",default="pipelined-final")
    p.add_argument("--quick",default="quickstart-v1")
    p.add_argument("--first",default="A05-06")
    p.add_argument("--check",default="A05-07")
    a=p.parse_args()
    for v in (a.build,a.ppe,a.run,a.previous,a.quick,a.first,a.check):
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*",v):
            p.error("invalid ID")
    root=lab.LAB
    run(a.mode,root/a.build,root/a.quick,root/a.previous,root/a.ppe,a.check,a.first,root/a.build/a.run,a.blocks)
