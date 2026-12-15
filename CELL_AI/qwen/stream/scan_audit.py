"""Audit interleaved page budgets with the immutable mapping in place."""
import argparse
import json
import math
from pathlib import Path
from typing import NamedTuple, Callable
import statistics as st
import audit
from prefetch_audit import ARCHIVE, schedule
from prefill_audit import TIMERS, distribution
from quad_audit import check, metrics, repeat_hashes, page_match
from packed_test import DIGEST
from keeper_audit import collect_run, check_vectors, confirm_replies, traffic
from stage import BUILD

OUT=BUILD.parent/"q710"
SERIES=("decode","sweep","live")
CAPS=(0,128,256,384,-1)


class Experiment(NamedTuple):
    dest: Path
    caps: tuple
    field: str
    match: Callable
    flag: str
    build: str
    window: str
    previous: str
    replies: str
    policy: Callable = None
    extras: tuple = ()


SCAN=Experiment(OUT,CAPS,"page_cap",page_match,"-DCELL_SCAN","packed-scan",
                "pages-all","Q07-09","scan-all-live.jsonl")


def check_scan(events,pages,exp=SCAN):
    first=events[0]
    if (first["event"]!="start" or first["budget"]!=26 or not first["trace"]
            or first["window"]!="replay" or events[-1]["event"]!="closed" or events[-1]["status"]!=0
            or events[-2]["event"]!="released" or events[-3]["event"]!="end"
            or events[-3]["steps"]!=26 or [r["steps"] for r in events if r.get("event")=="task"]!=[26]):
        raise ValueError("incomplete replay")
    rows=audit.audit_rows(events[1:-2])
    if len(rows)!=26:
        raise ValueError("replay length")
    caps=[exp.caps[0]]+[exp.caps[(start+i)%5] for start in (0,2,4,1,3) for i in range(5)]
    for i,(r,cap) in enumerate(zip(rows,caps)):
        if (r["id"]!=(15 if i else 16) or r["task"] or r["prompt"]!=18 or r["step"]!=i
                or r["replay"]!=1 or r["bytes"] or not exp.match(r,pages,cap)
                or min(r["swapin"],r["swapout"])<0 or r["floor_kib"]<32768
                or not all(math.isfinite(r[k]) and r[k]>=0 for k in TIMERS)):
            raise ValueError("replay position, page plan or clock")
    return rows


def summary(rows,exp=SCAN):
    results={}
    control=[r["seconds"] for r in rows[1:] if r[exp.field]==exp.caps[0]]
    for cap in exp.caps:
        group=[r for r in rows[1:] if r[exp.field]==cap]
        timers={k:distribution(r[k] for r in group) for k in (*TIMERS,*exp.extras)}
        time=timers["seconds"]["median"]
        diff=[x-r["seconds"] for x,r in zip(control,group)]
        results[str(cap)]=dict(timers=timers,tps=1/time,speedup=st.median(control)/time,
            min_available_kib=min(r["floor_kib"] for r in group),pages=group[0]["touches"],
            wins=sum(d>0 for d in diff),paired_s=st.median(diff))
    return results


def analyze(data,exp=SCAN):
    prev=audit.read(ARCHIVE/"Q07-08/summary.json")
    base=audit.read(ARCHIVE/exp.previous/"summary.json")
    pages=data["pages_per_job"]
    if (pages!=prev["pages_per_job"] or data["weights"]!=prev["weights"]
            or set(data["runs"])!=set(SERIES)):
        raise ValueError("weights or coverage")
    compiler=data["compiler"]
    if (DIGEST+"  quick_image" not in compiler or not {"-DCELL_KEEPER","-DCELL_PACKED=2",
            "-DCELL_QUAD=2","-DCELL_UPLINK","-DCELL_SCAN",exp.flag}<=set(compiler[3].split())
            or (exp==SCAN and "-DCELL_LEAD" in compiler[3].split())
            or (exp!=SCAN and "-DCELL_LEAD" not in compiler[3].split())):
        raise ValueError("wrong variant")
    for item in [*data["runs"].values(),data["probe"]]:
        start=item["events"][0]
        if (start["binary"]+"  stream" not in compiler or start["weights"]!=data["weights"]["sha256"]):
            raise ValueError("unexpected binary or weights")
    events=data["probe"]["events"]
    rows=check_scan(events,pages,exp)
    check_vectors(data["probe"],prev,"probe",rows[:2])
    result=dict(scan=summary(rows,exp),traffic=traffic(events,rows))
    for series,item in data["runs"].items():
        events=item["events"]
        rows=check(events,series,pages,exp.window,exp.policy)
        check_vectors(item,prev,series,rows)
        stats=metrics(events,series,rows)
        stats.update(traffic(events,rows))
        if series=="decode":
            stats["speedup"]=stats["decode_tps"]/base["summary"]["decode"]["decode_tps"]
        if series=="live":
            confirm_replies(data["replies"],prev,rows)
            stats["correct"]=prev["summary"]["live"]["all"]["correct"]
        result[series]=stats
    return result


def collect(folder,sessions,exp=SCAN):
    pages=schedule(audit.read(BUILD/"pack.json")["pieces"])
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    rows=check_scan(events,pages,exp)
    probe=dict(events=events,vectors=audit.vectors(folder,rows[:2],BUILD.parent/"q704/tasks"),
               step_hashes=repeat_hashes(folder,rows[:2]))
    data=dict(pages_per_job=pages,weights=audit.read(audit.LIVE/"signed.json"),
        compiler=(exp.dest/exp.build/"stream.compiler").read_text().splitlines(),
        probe=probe,replies=audit.lines(exp.dest/exp.replies),
        runs={k:collect_run(s,k,pages,exp.window,exp.policy) for k,s in zip(SERIES,sessions)})
    data["summary"]=analyze(data,exp)
    return data


def main(exp=SCAN):
    p=argparse.ArgumentParser()
    p.add_argument("probe",type=Path)
    p.add_argument("sessions",type=Path,nargs=3,metavar="SESSION",help="decode, sweep, live")
    args=p.parse_args()
    report=collect(args.probe,args.sessions,exp)
    (exp.dest/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for cap,r in report["summary"]["scan"].items():
        print(cap,r["timers"]["seconds"]["median"],r["wins"],r["speedup"])
    s=report["summary"]["decode"]
    print(s["timers"]["seconds"],s["speedup"],s["answer_s"])
    print("live",report["summary"]["live"])


if __name__=="__main__":
    main()
