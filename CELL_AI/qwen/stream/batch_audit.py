"""Audit independent PS3 requests, including their original KV order."""
import argparse
import json
import math
from pathlib import Path
import audit
import batch
import batch_cases as cases
import meter_audit as meter
from prefetch_audit import ARCHIVE
from prefill_audit import TIMERS, UNITS, distribution
from quad_audit import repeat_hashes
from packed_test import DIGEST
from keeper_audit import traffic
from recycle_audit import RECYCLE
from stage import BUILD

OUT=cases.OUT


def reference(base,series,task,step):
    item=base["runs"][series]
    records=[e for e in item["events"] if "step" in e]
    match=[(j,r) for j,r in enumerate(records) if r["task"]==task and r["step"]==step]
    if len(match)!=1:
        raise ValueError("no serial reference")
    j,r=match[0]
    return j,r["id"],{k:item["step_hashes"][k][j] for k in UNITS}


def flatten(name,rows,base):
    plan=cases.groups(name)
    flat=[]
    hashes={k:[] for k in UNITS}
    for r in rows:
        for lane,actual in zip(r["lanes"],r["ids"]):
            s,t,n=plan[r["task"]][lane]
            j,i,h=reference(base,s,t,r["step"])
            if r["step"]>=n or actual!=i:
                raise ValueError("unexpected greedy token")
            flat.append(dict(step=j,id=i))
            for k in hashes:
                hashes[k].append(h[k])
    return flat,hashes


def inspect_step(r,pages):
    elapsed=r["seconds"]
    if (not RECYCLE.policy(r,pages) or r["replay"] or r["bytes"] or r["floor_kib"]<32768
            or not all(math.isfinite(r[k]) and r[k]>=0 for k in TIMERS)
            or sum(r[k] for k in ("body","head","unpack","pageout","io"))>elapsed+1e-6):
        raise ValueError("timers or weight schedule")


def audit_groups(name,item,base):
    events=item["events"]
    plan=cases.groups(name)
    marks=iter(events[3:-3])
    position=0
    results=[]
    for ordinal,group in enumerate(plan):
        expected=[([0]*cases.LENGTHS[s][i],n) for s,i,n in group]
        reply=item["replies"][ordinal]
        seen=[]
        def consume():
            r=next(marks,None)
            if r is None:
                raise ValueError("missing step or accounting")
            seen.append(r)
            return r
        calculated=batch.execute(expected,ordinal,position,cases.budget(name)-position,
                                 lambda payload:None,consume,lambda ids:list(ids))
        rows=[r for r in seen if "step" in r]
        if len(rows)!=calculated["passes"] or len(reply["answers"])!=len(group):
            raise ValueError("bad group size")
        for r in rows:
            inspect_step(r,base["pages_per_job"])
        for (s,i,_),actual,recorded in zip(group,calculated["answers"],reply["answers"]):
            want=base["replies"][i]["text"] if s=="live" else "10" if s=="decode" else "1"
            actual["text"]=want
            if actual!=recorded:
                raise ValueError("changed answer or completion time")
        if reply!=calculated:
            raise ValueError("changed packet")
        position+=sum(len(r["lanes"]) for r in rows)
        results.append(dict(width=len(group),passes=len(rows),seconds=reply["seconds"],
                            ttft_s=rows[0]["seconds"],output=sum(len(r["ids"]) for r in rows),
                            swap_in=sum(r["swapin"] for r in rows),
                            min_available_kib=min(r["floor_kib"] for r in rows)))
    if (next(marks,None) is not None or len(item["replies"])!=len(plan)
            or events[-3]["steps"]!=position):
        raise ValueError("incomplete accounting")
    return results

def check_run(name,item,compiler,base):
    events=item["events"]
    start,setup,ready=events[:3]
    end,release,closed=events[-3:]
    wire=name not in ("pilot","boundary")
    flags=set(compiler[3].split())
    if (DIGEST+"  quick_image" not in compiler or not meter.FLAGS|{"-DCELL_MULTI"}<=flags
            or ("-DCELL_WIRETRACE" in flags)!=wire
            or start["binary"]+"  stream" not in compiler or start["weights"]!=base["weights"]["sha256"]
            or not start["batch"] or not start["trace"] or start.get("wire",False)!=wire
            or start["budget"]!=cases.budget(name) or start["window"]!="recycle-2"):
        raise ValueError("wrong variant or session")
    if ([e["event"] for e in (start,setup,ready,end,release,closed)]!=
            ["start","setup","ready","end","released","closed"] or closed["status"] or
            any(r.get("reason","ok")!="ok" or r.get("max_vram_kib",0)>225280 or
                r.get("min_available_kib",32768)<32768 or r.get("zram_kib",0) or
                not 1000<=r.get("cell_mC",1000)<70000 or
                not 1000<=r.get("rsx_mC",1000)<70000 for r in events)):
        raise ValueError("resource guard or unexpected session exit")
    groups=audit_groups(name,item,base)
    rows=[r for r in events if "step" in r]
    flat,hashes=flatten(name,rows,base)
    series=cases.groups(name)[0][0][0]
    if item["step_hashes"]!=hashes:
        raise ValueError("changed logits or layer state")
    for k,n in UNITS.items():
        v=item["vectors"][k]
        if (v["count"]!=n*len(flat) or v["reference"]!=base["runs"][series]["vectors"][k]["reference"]
                or not 0<=v["max_rel"]<=.001 or not 0<=v["max_abs"]<math.inf
                or k=="logits" and v["max_abs"]>.01):
            raise ValueError("reference mismatch")
    stats=traffic(events,rows)
    stats.update(meter.account(events,rows,item["outer_sectors"],[len(r["ids"]) for r in rows]))
    stats.update(groups=groups,steps=len(rows),tokens=len(flat),setup_s=setup["seconds"],
                 elapsed_s=closed["elapsed"],compute_s=sum(g["seconds"] for g in groups),
                 peak_rss_kib=max(r["rss_kib"] for r in rows),max_vram_kib=end["max_vram_kib"],
                 cell_mC=end["cell_mC"],rsx_mC=end["rsx_mC"])
    return stats

def summary(results):
    widths={}
    for n in range(1,5):
        repeated=[g for i in range(5) for g in results[f"width{i}"]["groups"] if g["width"]==n]
        if len(repeated)!=5 or any(g["passes"]!=2 or g["output"]!=2*n for g in repeated):
            raise ValueError("width coverage")
        timings=[g["seconds"]-g["ttft_s"] for g in repeated]
        widths[str(n)]=dict(ttft_s=distribution(g["ttft_s"] for g in repeated),
                            decode_s=distribution(timings),total_s=distribution(g["seconds"] for g in repeated),
                            decode_tps=distribution(n/t for t in timings),
                            queue_tps=distribution(2*n/g["seconds"] for g in repeated),
                            min_available_kib=min(g["min_available_kib"] for g in repeated))
    for n,g in widths.items():
        g["scale"]=g["decode_tps"]["median"]/widths["1"]["decode_tps"]["median"]
        g["efficiency"]=g["scale"]/int(n)
    pairs=[]
    for i in range(5):
        groups=results[f"pair{i}"]["groups"]
        serial=[g for g in groups if g["width"]==1]
        multi,=[g for g in groups if g["width"]==4]
        if (len(serial)!=4 or multi["output"]!=12 or sum(g["output"] for g in serial)!=12
                or multi["passes"]!=5 or sum(g["passes"] for g in serial)!=12):
            raise ValueError("pair coverage")
        s=sum(g["seconds"] for g in serial)
        v=sum(g["swap_in"] for g in serial)
        pairs.append(dict(serial_s=s,batch_s=multi["seconds"],serial_first_s=serial[0]["ttft_s"],
                          batch_first_s=multi["ttft_s"],speedup=s/multi["seconds"],
                          serial_mib=v/256,batch_mib=multi["swap_in"]/256,
                          saved_fraction=1-multi["swap_in"]/v))
    paired={k:distribution(p[k] for p in pairs) for k in pairs[0]}
    return dict(widths=widths,pairs=pairs,paired=paired,runs=results)


def analyze(data):
    base=audit.read(ARCHIVE/"Q07-14/summary.json")
    if (data["weights"]!=base["weights"] or set(data["runs"])!=set(cases.cases())
            or meter.analyze(base)!=base["summary"]):
        raise ValueError("missing experiments or altered weights")
    results={}
    for name,item in data["runs"].items():
        variant="packed-multi" if name in ("pilot","boundary") else "packed-wire"
        results[name]=check_run(name,item,data["compiler"][variant],base)
    return summary(results)


def collect_run(name,folder,base):
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    rows=[r for r in events if "step" in r]
    flat,_=flatten(name,rows,base)
    ref=BUILD.parent/("q706" if name=="boundary" else "q704")/"tasks"
    if audit.lines(OUT/f"{name}.input.jsonl")!=cases.requests(name):
        raise ValueError("changed request plan")
    return dict(events=events,replies=audit.lines(OUT/f"{name}.output.jsonl"),
                vectors=audit.vectors(folder,flat,ref),
                step_hashes=repeat_hashes(folder,flat),
                outer_sectors=meter.outer_pair(OUT/f"outer-{name}.start",OUT/f"outer-{name}.end"))


def collect(sessions):
    base=audit.read(ARCHIVE/"Q07-14/summary.json")
    data=dict(compiler={k:(OUT/k/"stream.compiler").read_text().splitlines()
                       for k in ("packed-multi","packed-wire")},
              weights=audit.read(audit.LIVE/"signed.json"),
              runs={name:collect_run(name,folder,base) for name,folder in zip(cases.cases(),sessions)})
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs=len(cases.cases()),metavar="SESSION",help=", ".join(cases.cases()))
    report=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for n,r in report["summary"]["widths"].items():
        print(n,r["decode_tps"]["median"],r["scale"])
    print("mixed",report["summary"]["paired"]["speedup"])
