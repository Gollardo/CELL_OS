"""Audit all steps, including first-token selection and traffic between tasks."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import numpy as np
from stage import BUILD

LIVE=BUILD.parent/"qresident"
TRIALS=["denied","orig-1","seq-1","pipe-1","seq-2","pipe-2","orig-2","pipe-3","orig-3","seq-3",
        "int8","bf-base","bf-pipe","memory"]


def read(p):
    return json.loads(p.read_text())


def lines(p):
    return [json.loads(x) for x in p.read_text().splitlines()]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def compare(expected,actual,idx,unit,ids=None):
    raw=actual.read_bytes()
    a=np.fromfile(expected,dtype=">f4").reshape(-1,unit)[idx].astype(np.float64)
    b=np.frombuffer(raw,dtype=">f4").reshape(-1,unit).astype(np.float64)
    if a.shape!=b.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("invalid trace")
    if ids is not None and any(x.argmax(1).tolist()!=ids for x in (a,b)):
        raise ValueError("argmax changed")
    x=a-b
    rel=np.linalg.norm(x,axis=1)/np.maximum(np.linalg.norm(a,axis=1),1e-30)
    peak=np.max(np.abs(x))
    if rel.max()>0.001 or (ids is not None and peak>0.01):
        raise ValueError(f"{actual} error {peak} {rel.max()}")
    return dict(count=b.size,max_abs=float(peak),max_rel=float(rel.max()),
                sha256=sha(raw),reference=sha(expected.read_bytes()))


def vectors(folder,rows,ref,live=False):
    idx=[i if live else r["step"] for i,r in enumerate(rows)]
    states=[j for i in idx for j in range(24*i,24*i+24)]
    return dict(logits=compare(ref.with_suffix(".logits"),folder/"steps.logits",idx,151936,
                               [r["id"] for r in rows]),
                hidden=compare(ref.with_suffix(".hidden"),folder/"steps.hidden",states,896))


def metrics(rows):
    later=[r for r in rows if r["step"]]
    seconds=statistics.mean(r["seconds"] for r in later)
    m=dict(decode_tps=1/seconds,first_s=statistics.median(r["seconds"] for r in rows if not r["step"]),
           peak_kib=max(r["rss_kib"] for r in rows))
    for k in ("seconds","io","unpack","body","head","pageout"):
        m[k]=statistics.mean(r[k] for r in later)
    return m


def audit_rows(events):
    if [x.get("event") for x in events[:2]]!=["setup","ready"] or events[-1]["event"]!="end":
        raise ValueError("incomplete")
    prev=(0,0,0)
    task=step=0
    rows=[]
    for i,x in enumerate(events):
        if "step" in x:
            if x["task"]!=task or x["step"]!=step or x["seconds"]<=0 or events[i+1].get("event")!="account":
                raise ValueError("wrong order or clock")
            if sum(x[k] for k in ("io","unpack","body","head","pageout"))>x["seconds"]+1e-6:
                raise ValueError("timer overlap")
            rows.append(x)
            step+=1
        if x.get("event")=="task":
            task+=1
            step=0
        if "logical" in x:
            cur=tuple(x[k] for k in ("logical","hdd_read","hdd_write"))
            if any(a<b for a,b in zip(cur,prev)) or x["steps"]!=len(rows):
                raise ValueError("counter reset")
            prev=cur
            if (x["max_vram_kib"]>225280 or x["min_available_kib"]<32768 or
                    not 1000<=x["cell_mC"]<70000 or not 1000<=x["rsx_mC"]<70000):
                raise ValueError("guard")
    return rows


def trial(key,meta):
    folder=BUILD/key
    spec=read(folder/"spec.json")
    events=lines(folder/"events.jsonl")
    rows=audit_rows(events)
    fmt=meta[spec["mode"]]
    snap={}
    for phase in ("start","end"):
        snap[phase]=dict(disk=list(map(int,(folder/(phase+".disk")).read_text().split())),
                         spu=(folder/(phase+".spu")).read_text().splitlines(),
                         errors=int((folder/(phase+".errors")).read_text()))
    if snap["start"]["errors"]!=snap["end"]["errors"] or any(len(t["spu"])!=6 for t in snap.values()):
        raise ValueError("device changed")
    data=dict(spec=spec,snapshot=snap,events=events)
    if key=="denied":
        if rows or events[2].get("reason")!="logical_reads" or events[-1]["logical"]!=0:
            raise ValueError("budget not enforced")
        return data
    if len(rows)!=sum(spec["sizes"]) or spec["weights"]!=fmt["sha256"]:
        raise ValueError("incomplete trial")
    ram=spec["policy"]=="ram"
    stride={4:476,8:924,16:1792}[fmt["bits"]]
    for r in rows:
        want=0 if ram else fmt["bytes"]+stride*(1 if r["step"] else r["prompt"])
        if r["bytes"]!=want:
            raise ValueError("incorrect weight reads")
    total=fmt["bytes"] if ram else sum(x["bytes"] for x in rows)
    if events[-1]["logical"]!=total or total>spec["budget"]*(1<<20):
        raise ValueError("logical budget")
    data["metrics"]=metrics(rows)
    data["vectors"]=vectors(folder,rows,BUILD/f"ref{fmt['bits']}/numpy")
    return data


def aggregate(trials):
    for k in ("logits","hidden"):
        runs=[trials[f"{p}-{n}"]["vectors"][k]["sha256"] for p in ("orig","seq","pipe") for n in (1,2,3)]
        if len(set(runs))!=1 or trials["bf-base"]["vectors"][k]["sha256"]!=trials["bf-pipe"]["vectors"][k]["sha256"]:
            raise ValueError("different numerical result for the same format")
    summary={}
    for mode in ("orig","seq","pipe","bf-base","bf-pipe","int8","memory"):
        batch=[d["metrics"] for k,d in trials.items() if k==mode or k.startswith(mode+"-")]
        summary[mode]={}
        for k in batch[0]:
            v=[m[k] for m in batch]
            summary[mode][k]=dict(n=len(v),median=statistics.median(v),min=min(v),max=max(v),
                                  sd=statistics.stdev(v) if len(v)>1 else None)
    return summary


def collect():
    pack=read(BUILD/"pack.json")
    trials={key:trial(key,pack["modes"]) for key in TRIALS}
    last=trials["memory"]["snapshot"]["end"]["disk"]
    base=trials["denied"]["spec"]["base"]
    total=[(last[i]-b)*512 for i,b in zip((2,6),base)]
    if not (0<=total[0]<=16*(1<<30) and 0<=total[1]<=2176*(1<<20)):
        raise ValueError("campaign budget")
    return dict(disk_revision="879bc15",source=pack["source"],formats=pack["modes"],
                compiler=(BUILD/"stream.compiler").read_text().splitlines(),
                campaign_read=total[0],campaign_write=total[1],trials=trials,summary=aggregate(trials),
                quality=read(BUILD/"quality.json"),screen=read(BUILD/"screen.json"))


def live_session(folder):
    events=lines(folder/"events.jsonl")
    start=events[0]
    start.pop("pid",None)
    if not start["trace"] or events[-1]["status"]!=0 or events[-2]["event"]!="released":
        raise ValueError("incomplete live trace")
    rows=audit_rows(events[1:-2])
    end=events[-3]
    if any(r["bytes"] for r in rows) or end["logical"]!=0:
        raise ValueError("disk fallback")
    if end["hdd_read"]>=32<<20 or end["hdd_write"]>=16<<20 or len(rows)>start["budget"]:
        raise ValueError("session budget exceeded")
    weights=read(LIVE/"signed.json")
    compiler=(LIVE/"stream.compiler").read_text().splitlines()
    if start["weights"]!=weights["sha256"] or start["binary"]+"  stream" not in compiler:
        raise ValueError("unexpected live weights or binary")
    scores=read(LIVE/"tasks.json")
    if sum(e.get("event")=="task" for e in events)!=len(scores["neg64"]):
        raise ValueError("task count mismatch")
    for idx,task in enumerate(scores["neg64"]):
        if [r["id"] for r in rows if r["task"]==idx]!=task["ids"]:
            raise ValueError("live answer mismatch")
    return dict(weights=weights,events=events,tasks=scores,metrics=metrics(rows),compiler=compiler,
                vectors=vectors(folder,rows,LIVE/"neg64",True))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--session",type=Path)
    args=p.parse_args()
    report=collect()
    if args.session:
        report["live"]=live_session(args.session)
    (BUILD/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("campaign bytes",report["campaign_read"],report["campaign_write"])
    for k,m in report["summary"].items():
        print(k,m["seconds"]["median"],m["decode_tps"]["median"])
    if "live" in report:
        print("live",report["live"]["metrics"])
