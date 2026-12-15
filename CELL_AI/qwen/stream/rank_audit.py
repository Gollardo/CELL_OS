"""Audit exact FP32 candidates, all hidden states, timing and I/O of Q07-17."""
import argparse
import json
import math
from pathlib import Path
import struct
import numpy as np
import audit
from batch_audit import inspect_step
from keeper_audit import traffic
import meter_audit as meter
from prefetch_audit import ARCHIVE
from prefill_audit import distribution
import rank
import rank_cases as cases
from rsx_audit import measure

OUT=cases.OUT
BINARY="8e3f77dcfeaaa089bdea0426aa62c22c89f8bdd11a29f512b68b546676d05a3d"
PLAN="0abaec32c1f852c8a80c6de6a5e8612444d6b9f3b0feba34586b0a71f443f9bc"
PRIVATE={"id","ids","full_ids","candidate_ids","score_bits","ties"}
STRIDE=24*896*4


def bits(x):
    return struct.unpack(">I",struct.pack(">f",x))[0]


def check_envelope(events):
    if (len(events)<9 or [r.get("event") for r in events[:3]+events[-3:]]!=
            ["start","setup","ready","end","released","closed"] or events[-1]["status"] or
            any(r.get("reason","ok")!="ok" or r.get("max_vram_kib",0)>225280 or
                r.get("min_available_kib",32768)<32768 or r.get("zram_kib",0) or
                not 1000<=r.get("cell_mC",1000)<70000 or
                not 1000<=r.get("rsx_mC",1000)<70000 for r in events)):
        raise ValueError("incomplete session or unexpected resource use")


def reference(name,x,chat,fills,bank):
    ids=x["candidate_ids"]
    idx=x["index"]
    if name in cases.fills.MODES:
        item=fills["runs"][name]
        prev=item["choices"][idx]
        use=[prev["candidate_ids"].index(i) for i in ids]
        if (x["labels"]!=[prev["labels"][k] for k in use] or x["prompt"]!=prev["prompt"] or
                sorted(use)!=[0,1]):
            raise ValueError("wrong FIM order")
        values=[bits(prev["scores"][k]) for k in use]
        expected=[prev["reference_scores"][k] for k in use]
        greedy=prev["id"]
    else:
        item=chat["runs"]["decode"]
        if idx!=0 or x["prompt"]!=18 or any(str(i) not in bank for i in ids):
            raise ValueError("unknown chat request")
        values=[bank[str(i)][0] for i in ids]
        expected=[bank[str(i)][1] for i in ids]
        greedy=item["events"][3]["id"]
    actual=[rank.score(v) for v in values]
    errors=[abs(a-b) for a,b in zip(actual,expected)]
    if not all(math.isfinite(e) and e<=item["vectors"]["logits"]["max_abs"] for e in errors):
        raise ValueError("failed numeric reference check")
    top=actual.index(max(actual))
    if actual.count(actual[top])!=1 or top!=expected.index(max(expected)):
        raise ValueError("unexpected winner or tie")
    return dict(bits=values,full=greedy,id=ids[top],max_error=max(errors),
                hidden=item["step_hashes"]["hidden"][idx])


def replay(events,plan,mode,replies,refs,hidden,trace):
    """Check all grouping, event ordering, winning IDs and output fields.
    The ordinary client drops token IDs and scores from its session log.
    For that case verify the returned scores directly and reconstruct only
    the omitted fields for protocol replay. Never infer a hidden hash."""
    marks=events[3:-3]
    if len(marks)!=3*len(plan) or len(replies)!=len(plan) or len(refs)!=len(plan):
        raise ValueError("incomplete packets")
    used=0
    values=[]
    errors=[]
    expected_hashes=[]
    rows=[]
    for j,(g,truth,reply) in enumerate(zip(plan,refs,replies)):
        r,account,task=marks[j*3:j*3+3]
        rows.append(r)
        flag=rank.selected(mode,j)
        ids=[t["id"] for t in truth]
        words={i:w for x in g for i,w in zip(x["candidate_ids"],x["labels"])}
        v=[b for t in truth for b in t["bits"]]
        values.extend(v)
        errors.extend(t["max_error"] for t in truth)
        expected_hashes.extend(t["hidden"] for t in truth)
        expected=dict(ids=ids,candidate_ids=[i for x in g for i in x["candidate_ids"]],
                      score_bits=v,ties=[0]*len(g),
                      full_ids=[-1 if flag else t["full"] for t in truth])
        if trace:
            if any(r.get(k)!=a for k,a in expected.items()):
                raise ValueError("dense PS3 reference changed")
        else:
            if (not flag or PRIVATE&set(r) or
                    [bits(y) for a in reply["answers"] for y in a["scores"]]!=v):
                raise ValueError("private log leak or score mismatch")
            r={**r,**expected}
        requests=[([0]*x["prompt"],x["candidate_ids"]) for x in g]
        check=rank.execute(requests,mode,j,used,events[0]["budget"]-used,lambda _:None,
                           iter((r,account,task)).__next__,lambda i:words[i[0]])
        if check!=reply:
            raise ValueError("answer diverged from device output")
        used+=len(g)
    if (used!=events[0]["budget"] or events[-3]["steps"]!=used or
            hidden!=(expected_hashes if trace else [])):
        raise ValueError("missing output or different hidden states")
    return rows,dict(answers=used,scores=len(values),hidden=len(hidden),max_abs=max(errors))


def io_stats(item,rows):
    events=item["events"]
    widths=[len(r["lanes"]) for r in rows]
    stats=traffic(events,rows)
    stats.update(meter.account(events,rows,item["outer_sectors"],widths))
    stats.update(steps=len(rows),setup_s=events[1]["seconds"],elapsed_s=events[-1]["elapsed"],
                 compute_s=sum(r["seconds"] for r in rows),peak_rss_kib=max(r["rss_kib"] for r in rows),
                 max_vram_kib=events[-3]["max_vram_kib"],
                 cell_mC=max(r.get("cell_mC",0) for r in events),
                 rsx_mC=max(r.get("rsx_mC",0) for r in events),
                 requested_mib=sum(measure(r)["requested_mib"] for r in rows))
    return stats


def compare(rows):
    if not rows or len(rows)%2:
        raise ValueError("unpaired sample")
    pairs=[]
    for j in range(0,len(rows),2):
        a,b=sorted(rows[j:j+2],key=lambda r:r["selected"])
        if (a["selected"],b["selected"])!=(0,1) or a["lengths"]!=b["lengths"]:
            raise ValueError("wrong pairing")
        pairs.append((a,b))
    def metrics(which):
        return {key:distribution(p[which][key] for p in pairs)
                for key in ("seconds","head","unpack","pageout","body","swapin","rsx_misses")}
    return dict(full=metrics(0),selected=metrics(1),
                saved_s=distribution(a["seconds"]-b["seconds"] for a,b in pairs),
                speedup=distribution(a["seconds"]/b["seconds"] for a,b in pairs),
                wins=sum(a["seconds"]>b["seconds"] for a,b in pairs))


def analyze(data):
    chat=audit.read(ARCHIVE/"Q08-01/summary.json")
    fills=audit.read(ARCHIVE/"Q09-03/summary.json")
    base=audit.read(ARCHIVE/"Q07-14/summary.json")
    plan=data["plan"]
    compiler=data["compiler"]
    if (audit.sha(json.dumps(plan,sort_keys=True).encode())!=PLAN or
            data["weights"]!=chat["weights"] or set(data["runs"])!=set(cases.SERIES) or
            meter.DIGEST+"  quick_image" not in compiler or BINARY+"  stream" not in compiler or
            not meter.FLAGS|{"-DCELL_MULTI","-DCELL_RANK","-DCELL_RSX_STATS"}<=set(compiler[3].split())):
        raise ValueError("changed fixture, model, build or coverage")
    stats={}
    all_rows={}
    for name in cases.SERIES:
        item=data["runs"][name]
        events=item["events"]
        check_envelope(events)
        start=events[0]
        trace=name!="plain"
        mode=cases.MODES[name]
        if (start["binary"]!=BINARY or start["weights"]!=data["weights"]["sha256"] or
                not start["rsx_stats"] or not start["batch"] or start["wire"] or start["prefix"] or
                start["trace"]!=trace or start["rank"]!=mode or start["window"]!="recycle-2" or
                start["fim"]!=(name in cases.fills.MODES) or start["budget"]!=cases.BUDGET[name]):
            raise ValueError("wrong session configuration")
        groups=plan[name]
        refs=[[reference(name,x,chat,fills,data["bank"]) for x in g] for g in groups]
        rows,verified=replay(events,groups,mode,item["replies"],refs,item["hidden"],trace)
        for r in rows:
            inspect_step(r,base["pages_per_job"])
        stats[name]={**io_stats(item,rows),**verified}
        all_rows[name]=rows
        if name in cases.fills.MODES:
            truth=cases.fills.records(name)
            actual=[a["text"] for r,o in zip(rows,item["replies"]) if r["selected"] for a in o["answers"]]
            if len(actual)!=len(truth):
                raise ValueError("FIM coverage")
            stats[name]["correct"]=sum(x==t["expected"] for x,t in zip(actual,truth))
    return dict(runs=stats,single=compare(all_rows["single0"]+all_rows["single1"]),
                fim=compare(all_rows["name"]+all_rows["operator"]))


def collect_run(name,folder,tok):
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    if audit.lines(OUT/f"{name}.input.jsonl")!=cases.groups(name,tok):
        raise ValueError("different input")
    traced=events[0]["trace"]
    hidden=folder/"steps.hidden"
    if hidden.exists()!=traced or (folder/"steps.logits").exists():
        raise ValueError("unexpected trace files")
    raw=hidden.read_bytes() if traced else b""
    if len(raw)!=STRIDE*cases.BUDGET[name]*int(traced):
        raise ValueError("truncated layer data")
    return dict(events=events,replies=audit.lines(OUT/f"{name}.output.jsonl"),
                hidden=[audit.sha(raw[i:i+STRIDE]) for i in range(0,len(raw),STRIDE)],
                outer_sectors=meter.outer_pair(OUT/f"outer-{name}.start",OUT/f"outer-{name}.end"))


def collect(dense,folders):
    tok=cases.tokenizer()
    plan={n:cases.details(n,tok) for n in cases.SERIES}
    prev=audit.read(ARCHIVE/"Q08-01/summary.json")["runs"]["decode"]
    # Only the first position is used. It is also the first row in Q07-04.
    with (dense/"steps.logits").open("rb") as f:
        raw=f.read(4*151936)
    ref=(OUT.parent/"q704/tasks.logits").read_bytes()
    if (audit.sha(raw)!=prev["step_hashes"]["logits"][0] or
            audit.sha(ref)!=prev["vectors"]["logits"]["reference"]):
        raise ValueError("unverified dense PS3 or NumPy reference")
    scores=np.frombuffer(raw,dtype=">u4")
    expected=np.frombuffer(ref,dtype=">f4")
    ids=sorted({i for g in plan["pilot"] for x in g for i in x["candidate_ids"]})
    data=dict(plan=plan,bank={str(i):[int(scores[i]),float(expected[i])] for i in ids},
              weights=audit.read(audit.LIVE/"signed.json"),
              compiler=(OUT/"packed-rank/stream.compiler").read_text().splitlines(),
              runs={n:collect_run(n,p,tok) for n,p in zip(cases.SERIES,folders)})
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("dense",type=Path,help="Q08-01 decode session")
    p.add_argument("sessions",type=Path,nargs=len(cases.SERIES),metavar="SESSION",help=", ".join(cases.SERIES))
    args=p.parse_args()
    result=collect(args.dense,args.sessions)
    (OUT/"summary.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    for mode in ("single","fim"):
        print(mode,result["summary"][mode]["speedup"])
