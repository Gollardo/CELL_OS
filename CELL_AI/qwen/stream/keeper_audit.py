"""Audit immutable-page experiments with independent references and earlier PS3 vectors."""
import argparse
import json
from pathlib import Path
import math
import audit
from prefetch_audit import ARCHIVE, schedule
from prefill_audit import UNITS
from quad_audit import check, metrics, repeat_hashes
from packed_audit import compare_vectors
from packed_test import DIGEST
import keeper_test as probe
from stage import BUILD

OUT=probe.OUT
SERIES=("pilot","decode","sweep","live")


def collect_run(folder,series,pages,window="resident",policy=None):
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    rows=check(events,series,pages,window,policy)
    ref=BUILD.parent/("q706" if series=="sweep" else "q704")/"tasks"
    return dict(events=events,vectors=audit.vectors(folder,rows,ref,series in ("sweep","live")),
                step_hashes=repeat_hashes(folder,rows))


def check_vectors(item,prev,series,rows):
    if series not in ("pilot","probe"):
        compare_vectors(item,prev["runs"][series]["all"],rows)
        return
    old=prev["runs"]["decode"]["all"]
    for name,size in UNITS.items():
        v=item["vectors"][name]
        if (v["count"]!=size*len(rows) or not 0<=v["max_rel"]<=.001
                or not math.isfinite(v["max_abs"]) or not v["max_abs"]>=0
                or (name=="logits" and v["max_abs"]>.01)
                or v["reference"]!=old["vectors"][name]["reference"]
                or item["step_hashes"][name]!=old["step_hashes"][name][:len(rows)]):
            raise ValueError("prefix mismatch")


def traffic(events,rows):
    ready=events[2]
    end,release=events[-3:-1]
    incoming=end["pswpin"]-ready["pswpin"]
    outgoing=end["pswpout"]-ready["pswpout"]
    if (not 0<=end["hdd_read"]<=release["read"]<32<<20
            or not 0<=end["hdd_write"]<=release["write"]<16<<20
            or not 0<=sum(r["swapout"] for r in rows)<=outgoing
            or not 0<=sum(r["swapin"] for r in rows)<=incoming
            or end["zram_kib"]!=0 or end["vram_kib"]>=24576
            or not 0<ready["pswpout"] or end["max_vram_kib"]>225280
            or not (0<events[1]["seconds"]<events[-1]["elapsed"]<events[0]["seconds"]+30)
            or any(r["seconds"]<=0 or r["floor_kib"]<end["min_available_kib"] for r in rows)):
        raise ValueError("traffic or timer anomaly")
    return dict(loaded_pages=ready["pswpout"],read_pages=incoming,rewrite_pages=outgoing,
                min_available_kib=end["min_available_kib"])


def confirm_replies(replies,prev,rows):
    if len(replies)!=len(prev["replies"]):
        raise ValueError("reply count")
    for i,(current,old) in enumerate(zip(replies,prev["replies"])):
        if (any(current[k]!=old[k] for k in ("text","finish","remaining")) or
                not abs(sum(r["seconds"] for r in rows if r["task"]==i)-current["seconds"])<=1e-6):
            raise ValueError("reply or clock changed")


def analyze(data):
    prev=audit.read(ARCHIVE/"Q07-08/summary.json")
    pages=data["pages_per_job"]
    if (pages!=prev["pages_per_job"] or data["weights"]!=prev["weights"] or set(data["runs"])!=set(SERIES)):
        raise ValueError("weights or coverage")
    sample=data["probe"]
    if probe.check(sample["events"])!=sample["summary"]:
        raise ValueError("invalid probe")
    compiler=data["compiler"]
    if (DIGEST+"  quick_image" not in compiler or not {"-DCELL_KEEPER","-DCELL_PACKED=2",
            "-DCELL_QUAD=2","-DCELL_UPLINK"}<=set(compiler[3].split()) or
            not all(r in compiler for r in sample["manifest"] if r.endswith(".h"))):
        raise ValueError("wrong binary or source hashes")
    result={}
    for series,item in data["runs"].items():
        events=item["events"]
        if (events[0]["binary"]+"  stream" not in compiler
                or events[0]["weights"]!=data["weights"]["sha256"]):
            raise ValueError("unexpected binary or weights")
        rows=check(events,series,pages,"resident")
        check_vectors(item,prev,series,rows)
        stats=metrics(events,"repeat" if series=="pilot" else series,rows)
        stats.update(traffic(events,rows))
        if series=="decode":
            stats["speedup"]=stats["decode_tps"]/prev["summary"]["decode"]["all"]["decode_tps"]
        if series=="live":
            confirm_replies(data["replies"],prev,rows)
            stats["correct"]=prev["summary"]["live"]["all"]["correct"]
        result[series]=stats
    return result


def collect(sessions):
    pages=schedule(audit.read(BUILD/"pack.json")["pieces"])
    data=dict(pages_per_job=pages,weights=audit.read(audit.LIVE/"signed.json"),
        compiler=(OUT/"packed-keeper/stream.compiler").read_text().splitlines(),
        probe=audit.read(OUT/"probe.json"),replies=audit.lines(OUT/"resident-keeper-live.jsonl"),
        runs={k:collect_run(folder,k,pages) for k,folder in zip(SERIES,sessions)})
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs=4,metavar="SESSION",help="pilot, decode, sweep, live")
    report=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for name,r in report["summary"].items():
        print(name,r["loaded_pages"],r["read_pages"],r["rewrite_pages"],r["min_available_kib"])
    s=report["summary"]["decode"]
    print(s["timers"]["seconds"],s["speedup"],s["answer_s"])
    print("live",report["summary"]["live"])
