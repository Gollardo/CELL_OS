"""Audit Q07-14. Task reads and system swap-ins overlap, never sum them."""
import argparse
import json
from pathlib import Path
import audit
from prefetch_audit import ARCHIVE, schedule
from quad_audit import check, metrics
from packed_test import DIGEST
from keeper_audit import collect_run, check_vectors, confirm_replies, traffic
from recycle_audit import RECYCLE
from meter import Meter, TASK
from stage import BUILD

OUT=BUILD.parent/"q714"
SERIES=("live","decode","sweep")
FLAGS={"-DCELL_UPLINK","-DCELL_PACKED=2","-DCELL_QUAD=2","-DCELL_KEEPER","-DCELL_SCAN",
       "-DCELL_LEAD","-DCELL_WARM","-DCELL_RECYCLE","-DCELL_METER"}


def outer_file(path):
    # The read-only SSH snapshots contain one raw /sys/block/cellr1/stat line.
    matches=[line.split() for line in path.read_text().splitlines()
             if len(line.split())>=11 and all(x.isdecimal() for x in line.split())]
    if len(matches)!=1:
        raise ValueError("missing or ambiguous disk stats")
    return [int(matches[0][i]) for i in (2,6)]


def outer_pair(start,end):
    return [outer_file(start),outer_file(end)]


def account(events,rows,outer,widths=None):
    meter=Meter()
    for r in events:
        meter.observe(r)
    ready,end,released=events[2],events[-3],events[-2]
    marks=[r for r in events if r.get("event") in ("ready","account")]
    if (len(marks)!=len(rows)+1 or len(outer)!=2
            or any(len(sample)!=2 or any(type(n) is not int or n<0 for n in sample) for sample in outer)):
        raise ValueError("I/O coverage")
    outside=[(b-a)*512 for a,b in zip(*outer)]
    if not (outside[0]>=released["read"] and outside[1]>=released["write"]):
        raise ValueError("outer sample excludes release")
    if widths is None:
        widths=[1]*len(rows)
    if len(widths)!=len(rows) or any(type(w) is not int or w<1 or w>4 for w in widths):
        raise ValueError("invalid batch widths")
    step=0
    for row,before,after,width in zip(rows,marks,marks[1:],widths):
        step+=width
        # Reader counters are per forward pass, Linux units of 512 bytes.
        issued=after["task_read"]-before["task_read"]
        if (row["reader_blocks"]*512>issued or issued%512 or row["bytes"] or
                row["swapin"]<0 or row["swapin"]>after["pswpin"]-before["pswpin"] or
                row["swapout"]<0 or row["swapout"]>after["pswpout"]-before["pswpout"] or
                after["steps"]!=step):
            raise ValueError("inconsistent read or swap counters")
    result={k:end[k]-ready[k] for k in TASK}
    result["swap_read"]=(end["pswpin"]-ready["pswpin"])*4096
    result["reader_read"]=sum(r["reader_blocks"] for r in rows)*512
    # Signed difference for diagnosis only. No per-device attribution.
    result["task_minus_global_swap"]=result["task_read"]-result["swap_read"]
    result.update(engine_read=end["hdd_read"],engine_write=end["hdd_write"],
                  release_read=released["read"],release_write=released["write"],
                  outer_read=outside[0],outer_write=outside[1])
    return result


def analyze(data):
    prev=audit.read(ARCHIVE/"Q07-08/summary.json")
    base=audit.read(ARCHIVE/"Q07-13/summary.json")
    pages=data["pages_per_job"]
    if (pages!=prev["pages_per_job"] or data["weights"]!=prev["weights"]
            or set(data["runs"])!=set(SERIES)):
        raise ValueError("weights or coverage")
    compiler=data["compiler"]
    if DIGEST+"  quick_image" not in compiler or not FLAGS<=set(compiler[3].split()):
        raise ValueError("wrong variant")
    result={}
    for series,item in data["runs"].items():
        events=item["events"]
        if (events[0]["binary"]+"  stream" not in compiler or events[0]["weights"]!=data["weights"]["sha256"]):
            raise ValueError("unexpected binary or weights")
        rows=check(events,series,pages,RECYCLE.window,RECYCLE.policy)
        check_vectors(item,prev,series,rows)
        stats=metrics(events,series,rows)
        stats.update(traffic(events,rows))
        stats.update(account(events,rows,item["outer_sectors"]))
        if series=="decode":
            stats["speedup"]=stats["decode_tps"]/base["summary"]["decode"]["decode_tps"]
        if series=="live":
            confirm_replies(data["replies"],prev,rows)
            stats["correct"]=prev["summary"]["live"]["all"]["correct"]
        result[series]=stats
    return result


def collect(sessions):
    pages=schedule(audit.read(BUILD/"pack.json")["pieces"])
    runs={}
    for series,folder in zip(SERIES,sessions):
        item=collect_run(folder,series,pages,RECYCLE.window,RECYCLE.policy)
        item["outer_sectors"]=outer_pair(OUT/f"outer-{series}.start",OUT/f"outer-{series}.end")
        runs[series]=item
    data=dict(pages_per_job=pages,weights=audit.read(audit.LIVE/"signed.json"),
        compiler=(OUT/"packed-meter/stream.compiler").read_text().splitlines(),
        replies=audit.lines(OUT/"meter-live.jsonl"),runs=runs)
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs=3,metavar="SESSION",help="live, decode, sweep")
    report=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for name,r in report["summary"].items():
        print(name,r["task_read"],r["swap_read"],r["hdd_read"],r["release_read"],r["outer_read"])
