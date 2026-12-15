"""Audit Q07-08 signed64 movement against the accepted Q07-07 traces."""
from pathlib import Path
import argparse
import json
import math
import audit
from prefetch_audit import ARCHIVE, schedule
from prefill_audit import UNITS
from quad_audit import GROUPS, check, metrics, repeat_hashes
from quad_test import check as check_arithmetic
from packed_test import DIGEST, OUT
from stage import BUILD

FOLDERS={"ppe":BUILD.parent/"q707/quad-all","body":OUT/"packed","all":OUT/"packed-all"}
MODES={"decode":{"ppe","body","all"},"sweep":{"ppe","all"},"live":{"all"}}


def baseline(series):
    return "prefill" if series=="sweep" else "all"


def compare_vectors(item,old,rows):
    for name,size in UNITS.items():
        v=item["vectors"][name]
        ref=old["vectors"][name]
        if (v["count"]!=size*len(rows) or not 0<=v["max_rel"]<=.001
                or not (0<=v["max_abs"] and math.isfinite(v["max_abs"])) or (name=="logits" and v["max_abs"]>.01)
                or v["reference"]!=ref["reference"] or v["sha256"]!=ref["sha256"]
                or item["step_hashes"][name]!=old["step_hashes"][name]):
            raise ValueError("unpack changed results")


def verify_build(data,mode,events):
    start=events[0]
    compiler=data["compiler"][mode]
    if mode=="ppe":
        prior=audit.read(ARCHIVE/"Q07-07/summary.json")["compiler"]["all"]
        if (compiler!=prior or start["binary"]+"  stream" not in prior
                or start["weights"]!=data["weights"]["sha256"]):
            raise ValueError("unverified control")
        return
    if (start["binary"]+"  stream" not in compiler or start["weights"]!=data["weights"]["sha256"]
            or DIGEST+"  quick_image" not in compiler
            or "-DCELL_QUAD=2" not in compiler[3].split()
            or ("-DCELL_PACKED="+("1" if mode=="body" else "2")) not in compiler[3].split()):
        raise ValueError("binary mismatch")


def analyze(data):
    prev=audit.read(ARCHIVE/"Q07-07/summary.json")
    pages=data["pages_per_job"]
    if (pages!=prev["pages_per_job"] or data["weights"]!=prev["weights"] or set(data["runs"])!=set(MODES)
            or set(data["arithmetic"])!=set(FOLDERS)-{"ppe"}):
        raise ValueError("weights or coverage")
    for test in data["arithmetic"].values():
        if test["program"]!=DIGEST or check_arithmetic(test["events"])!=test["max_rel"]:
            raise ValueError("arithmetic mismatch")
    result={}
    for series,modes in MODES.items():
        runs=data["runs"][series]
        if set(runs)!=modes:
            raise ValueError("missing run")
        result[series]={}
        for mode,item in sorted(runs.items()):
            events=item["events"]
            verify_build(data,mode,events)
            rows=check(events,series,pages,"resident")
            compare_vectors(item,prev["runs"][series][baseline(series)],rows)
            result[series][mode]=metrics(events,series,rows)
    for s in result["decode"].values():
        s["speedup"]=s["decode_tps"]/result["decode"]["ppe"]["decode_tps"]
    rows=check(data["runs"]["live"]["all"]["events"],"live",pages,"resident")
    if len(data["replies"])!=len(prev["replies"]):
        raise ValueError("reply count")
    for i,(current,old) in enumerate(zip(data["replies"],prev["replies"])):
        if (any(current[k]!=old[k] for k in ("text","finish","remaining")) or
                abs(sum(r["seconds"] for r in rows if r["task"]==i)-current["seconds"])>1e-6):
            raise ValueError("reply or clock changed")
    result["live"]["all"]["correct"]=prev["summary"]["live"]["all"]["correct"]
    item=data["prefetch"]
    verify_build(data,"all",item["events"])
    rows=check(item["events"],"decode",pages)
    compare_vectors(item,prev["runs"]["decode"]["all"],rows)
    result["prefetch"]=metrics(item["events"],"decode",rows)
    return result


def collect(folders):
    pages=schedule(audit.read(BUILD/"pack.json")["pieces"])
    data=dict(pages_per_job=pages,weights=audit.read(audit.LIVE/"signed.json"),
        compiler={},runs={k:{} for k in MODES},arithmetic={},replies=audit.lines(OUT/"resident-all-live.jsonl"))
    binaries={}
    for mode,path in FOLDERS.items():
        if mode!="ppe":
            data["arithmetic"][mode]=audit.read(path/"arithmetic.json")
        data["compiler"][mode]=(path/"stream.compiler").read_text().splitlines()
        binaries[audit.sha((path/"stream").read_bytes())]=mode
    for folder in folders:
        events=audit.lines(folder/"events.jsonl")
        events[0].pop("pid",None)
        mode=binaries[events[0]["binary"]]
        series=GROUPS[events[0]["budget"]]
        if events[0]["window"]=="pages-384":
            if "prefetch" in data or (mode,series)!=("all","decode"):
                raise ValueError("unexpected prefetch run")
            rows=check(events,series,pages)
            vectors=audit.vectors(folder,rows,BUILD.parent/"q704/tasks",False)
            data["prefetch"]=dict(events=events,vectors=vectors,step_hashes=repeat_hashes(folder,rows))
            continue
        if mode in data["runs"][series]:
            raise ValueError("duplicate session")
        rows=check(events,series,pages,"resident")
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
    for mode,s in report["summary"]["decode"].items():
        print(mode,s["timers"]["seconds"],s["speedup"],s["answer_s"])
    print("live",report["summary"]["live"]["all"])
