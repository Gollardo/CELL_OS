"""Audit the six-SPU transformer experiment, including repeated decode and task scores."""
import argparse
import json
import math
from pathlib import Path
import statistics as st
import audit
from prefetch_audit import ARCHIVE, ANSWER, schedule
from prefill_audit import LENGTHS, MAC, TIMERS, UNITS, distribution
from quad_test import OUT, DIGEST, check as check_arithmetic
from stage import BUILD

FOLDERS={"tile-reg":BUILD.parent/"q706/tile-reg","prefill":OUT/"quad","all":OUT/"quad-all"}
GROUPS={9:"repeat",5:"sweep",13:"decode",12:"live"}
MODES={"repeat":{"prefill","all"},"sweep":{"prefill"},"decode":{"tile-reg","all"},"live":{"all"}}
TASKS=[(18,ANSWER),(24,[1249,470,279]),(22,[2810,151645]),(18,[31615,151645])]


def spec(series):
    return {"pilot":[(18,ANSWER)],"repeat":[(18,ANSWER)]+[(18,[16])]*4,"sweep":[(n,[16]) for n in LENGTHS],
            "decode":[(18,ANSWER)]+[(18,[16,15])]*4,"live":TASKS}[series]


def page_match(r,pages,cap):
    counts=pages if cap<0 else [min(cap,n) for n in pages]
    return (r["page_cap"]==cap and r["zone_mib"]==192 and r["ahead"]==int(cap!=0)
            and r["jobs"]==(len(pages) if cap else 0) and r["touches"]==sum(counts)
            and r["largest"]==max(counts))


def lead_match(r,pages,lead):
    if r["lead_mib"]!=lead:
        return False
    if not lead:
        return page_match(r,pages,-1)
    return (r["zone_mib"],r["ahead"],r["page_cap"],r["jobs"],r["touches"],r["largest"])==(
        192,1,-1,192,49152,256)


def check(events,series,pages,window="pages-384",policy=None):
    caps={"resident":0,"pages-0":0,"pages-128":128,"pages-256":256,"pages-384":384,"pages-all":-1}
    leads={f"lead-{i}":i for i in (4,6,8,12)}
    if policy is None and window not in caps and window not in leads:
        raise ValueError("unexpected policy")
    cap=caps.get(window,-1)
    plan=spec(series)
    expected=[(i,p,j,tid) for i,(p,out) in enumerate(plan) for j,tid in enumerate(out)]
    first=events[0]
    if (first["event"]!="start" or not first["trace"] or first["budget"]!=len(expected)
            or first["window"]!=window or events[-1]["event"]!="closed" or events[-1]["status"]!=0
            or events[-2]["event"]!="released" or events[-3]["event"]!="end"
            or events[-3]["steps"]!=len(expected)):
        raise ValueError("unverified session")
    rows=audit.audit_rows(events[1:-2])
    if ([(r["task"],r["prompt"],r["step"],r["id"]) for r in rows]!=expected or
            [e["steps"] for e in events if e.get("event")=="task"]!=
            [sum(len(t) for _,t in plan[:i+1]) for i in range(len(plan))]):
        raise ValueError("input length, task order or output changed")
    for r in rows:
        if policy is not None:
            valid=policy(r,pages)
        else:
            valid=lead_match(r,pages,leads[window]) if window in leads else page_match(r,pages,cap)
        if (r["replay"] or r["bytes"] or not valid or r["floor_kib"]<32768
                or min(r["swapin"],r["swapout"])<0
                or not all(math.isfinite(r[k]) and r[k]>=0 for k in TIMERS)):
            raise ValueError("page schedule or clock")
    end,release=events[-3:-1]
    if (end["logical"] or end["hdd_read"]>=32<<20 or end["hdd_write"]>=16<<20
            or release["read"]<end["hdd_read"] or release["write"]<end["hdd_write"]
            or any(x.get("zram_kib",0)>8192 or x.get("reason","ok")!="ok" for x in events)):
        raise ValueError("device guard")
    return rows


def metrics(events,series,rows):
    first=[x for x in rows if x["step"]==0]
    later=[x for x in rows if x["step"]]
    result=dict(min_available_kib=events[-3]["min_available_kib"],
        peak_rss_kib=max(x["rss_kib"] for x in rows),setup_s=events[1]["seconds"],
        total_s=events[-1]["elapsed"],hdd_read=events[-2]["read"],hdd_write=events[-2]["write"])
    if series=="sweep":
        result["curve"]=[dict(prompt=x["prompt"],ttft_s=x["seconds"],body_s=x["body"],
            input_tps=x["prompt"]/x["seconds"],gflops=x["prompt"]*2*MAC/1e9/x["body"])
            for x in first]
    elif series=="live":
        result.update(compute_s=sum(r["seconds"] for r in rows),
                      ttft_s=st.mean(r["seconds"] for r in first),
                      decode_tps=len(later)/sum(r["seconds"] for r in later))
    else:
        focus=first if series=="repeat" else [x for x in later if x["step"]==1]
        result["timers"]={k:distribution(x[k] for x in focus) for k in TIMERS}
        time=result["timers"]["seconds"]["median"]
        result["gflops"]=(18 if series=="repeat" else 1)*2*MAC/1e9/result["timers"]["body"]["median"]
        result["answer_s"]=sum(x["seconds"] for x in rows[:5])
        result["ttft_s"]=st.median(r["seconds"] for r in first)
        result["decode_tps"]=1/time if series=="decode" else 4/sum(r["seconds"] for r in later)
    return result


def repeat_hashes(folder,rows):
    """Match every repeated prompt, including the second token in decode trials."""
    result={}
    for name,width in UNITS.items():
        raw=(folder/("steps."+name)).read_bytes()
        if len(raw)!=4*width*len(rows):
            raise ValueError("truncated trace")
        result[name]=[audit.sha(raw[4*width*i:4*width*(i+1)]) for i in range(len(rows))]
    return result

def analyze(data):
    prev=audit.read(ARCHIVE/"Q07-06/summary.json")
    pages=data["pages_per_job"]
    if (pages!=prev["pages_per_job"] or data["weights"]!=prev["weights"] or set(data["runs"])!=set(MODES)
            or data["arithmetic"]["program"]!=DIGEST or
            check_arithmetic(data["arithmetic"]["events"])!=data["arithmetic"]["max_rel"]):
        raise ValueError("arithmetic, weights or coverage")
    result={}
    for series,modes in MODES.items():
        runs=data["runs"][series]
        if set(runs)!=modes:
            raise ValueError("missing or duplicate run")
        result[series]={}
        for mode,item in sorted(runs.items()):
            events=item["events"]
            start=events[0]
            compiler=data["compiler"][mode]
            if (start["binary"]+"  stream" not in compiler or start["weights"]!=data["weights"]["sha256"]
                    or (mode=="tile-reg" and compiler!=prev["compiler"][mode])
                    or (mode!="tile-reg" and (DIGEST+"  quick_image" not in compiler or
                          ("-DCELL_QUAD="+("1" if mode=="prefill" else "2")) not in compiler[3].split()))):
                raise ValueError("binary mismatch")
            rows=check(events,series,pages)
            for name,size in UNITS.items():
                v=item["vectors"][name]
                reference=prev["runs"]["sweep" if series=="sweep" else "repeat"]["control"]["vectors"][name]
                if (v["count"]!=size*len(rows) or not 0<=v["max_rel"]<=.001
                        or not math.isfinite(v["max_abs"]) or (name=="logits" and v["max_abs"]>.01)
                        or v["reference"]!=reference["reference"]):
                    raise ValueError("numerical mismatch")
                hashes=item["step_hashes"][name]
                if len(hashes)!=len(rows):
                    raise ValueError("missing step hashes")
                if series in ("repeat","decode"):
                    for i,row in enumerate(rows):
                        if hashes[i]!=hashes[row["step"]]:
                            raise ValueError("unstable output")
            result[series][mode]=metrics(events,series,rows)
    def hashes(series,mode,name):
        return data["runs"][series][mode]["step_hashes"][name]
    for name in UNITS:
        if (hashes("repeat","prefill",name)[0]!=hashes("repeat","all",name)[0]
                or hashes("sweep","prefill",name)[0]!=hashes("repeat","all",name)[0]
                or hashes("repeat","all",name)[:5]!=hashes("decode","all",name)[:5]
                or hashes("repeat","all",name)[:5]!=hashes("live","all",name)[:5]):
            raise ValueError("inconsistent path")
    group=data["runs"]["live"]["all"]
    rows=check(group["events"],"live",pages)
    answers=data["replies"]
    old=audit.read(ARCHIVE/"Q07-04/summary.json")["live"]
    if len(answers)!=len(TASKS):
        raise ValueError("reply count")
    for i,reply in enumerate(answers):
        if (any(reply[k]!=old["replies"][i][k] for k in ("text","finish","remaining")) or
                abs(sum(r["seconds"] for r in rows if r["task"]==i)-reply["seconds"])>1e-6):
            raise ValueError("mixed task or time mismatch")
    result["live"]["all"]["correct"]=sum(s["text"].strip()==t["expected"]
                                         for s,t in zip(answers,old["tasks"]))
    return result


def collect(folders):
    pages=schedule(audit.read(BUILD/"pack.json")["pieces"])
    data=dict(pages_per_job=pages,weights=audit.read(audit.LIVE/"signed.json"),
        compiler={},runs={k:{} for k in MODES},arithmetic=audit.read(OUT/"quad/arithmetic.json"),
        replies=audit.lines(OUT/"live.jsonl"))
    binaries={}
    for mode,path in FOLDERS.items():
        data["compiler"][mode]=(path/"stream.compiler").read_text().splitlines()
        binaries[audit.sha((path/"stream").read_bytes())]=mode
    for folder in folders:
        events=audit.lines(folder/"events.jsonl")
        events[0].pop("pid",None)
        mode=binaries[events[0]["binary"]]
        series=GROUPS[events[0]["budget"]]
        if mode in data["runs"][series]:
            raise ValueError("duplicate session")
        rows=check(events,series,pages)
        ref=BUILD.parent/("q706" if series=="sweep" else "q704")/"tasks"
        vectors=audit.vectors(folder,rows,ref,series in ("sweep","live"))
        data["runs"][series][mode]=dict(events=events,vectors=vectors,
                                          step_hashes=repeat_hashes(folder,rows))
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs="+")
    report=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for key in ("repeat","decode"):
        for mode,s in report["summary"][key].items():
            print(key,mode,s["timers"]["seconds"],s["answer_s"])
    print("live",report["summary"]["live"]["all"])
