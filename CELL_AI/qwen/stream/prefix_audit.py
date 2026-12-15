"""Audit exact KV reuse, including shorter prompts, resets and continuation."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
import audit
from prefetch_audit import ARCHIVE
from prefill_audit import UNITS, distribution
from quad_audit import repeat_hashes
from packed_test import DIGEST
from keeper_audit import traffic
import meter_audit as meter
from batch_audit import inspect_step
import prefix_cases as cases
from stage import BUILD

OUT=cases.OUT


def cached_rows(old,current,reset):
    if reset:
        return 0
    return max(i for i in range(len(current)) if old[:i]==current[:i])


def trace_indices(name,rows):
    # The reference program records the entire first decode answer, or one
    # position per independent input in each of the two remaining series.
    plan=cases.plan(name)
    return [dict(id=r["id"],step=r["step"] if name=="decode" else plan[r["task"]][0]) for r in rows]


def audit_scores(record):
    a,b=record["a"],record["b"]
    if (not all(math.isfinite(z) for z in (a,b,record["difference"])) or
            abs(record["difference"]-(a-b))>1e-5 or
            record["top"] not in (32,33) or record["text"]!=("A" if record["top"]==32 else "B")
            or record["top"]!=(32 if a>=b else 33)):
        raise ValueError("unverified A/B score")


def collect_run(name,folder,tok):
    from agent import ask
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    rows=audit.audit_rows(events[1:-2])
    if audit.lines(OUT/f"{name}.input.jsonl")!=cases.requests(name):
        raise ValueError("unexpected inputs")
    items=cases.requests(name)
    prompts=[ask.encode(tok,x["task"]) for x in items]
    ref=BUILD.parent/("q704" if name=="decode" else "q706" if name=="boundary" else "q716")/"tasks"
    result=dict(events=events,replies=audit.lines(OUT/f"{name}.output.jsonl"),prompts=prompts,
                step_hashes=repeat_hashes(folder,rows),vectors=audit.vectors(folder,trace_indices(name,rows),ref),
                outer_sectors=meter.outer_pair(OUT/f"outer-{name}.start",OUT/f"outer-{name}.end"))
    if name.startswith("pair"):
        scores=np.fromfile(folder/"steps.logits",dtype=">f4").reshape(-1,151936)
        result["choices"]=[dict(a=float(r[32]),b=float(r[33]),difference=float(r[32]-r[33]),
                                top=int(r.argmax()),text=tok.decode([int(r.argmax())])) for r in scores]
    return result


def compare(name,item,rows,base):
    if name=="decode":
        reference=base["runs"]["decode"]
    elif name=="boundary":
        reference=base["runs"]["sweep"]
    else:
        reference=None
    for key,width in UNITS.items():
        v=item["vectors"][key]
        hashes=item["step_hashes"][key]
        if (len(hashes)!=len(rows) or v["count"]!=width*len(rows) or
                not 0<=v["max_rel"]<=.001 or not 0<=v["max_abs"]<math.inf or
                key=="logits" and v["max_abs"]>.01):
            raise ValueError("invalid vector comparison")
        if reference is not None:
            indices=range(len(rows)) if name=="decode" else [t for t,_ in cases.plan(name)]
            if (hashes!=[reference["step_hashes"][key][i] for i in indices]
                    or v["reference"]!=reference["vectors"][key]["reference"]):
                raise ValueError("changed historical trace")
        elif hashes[:8]!=hashes[8:]:
            raise ValueError("changed cache trace")


def check_run(name,item,data,base):
    events=item["events"]
    rows=audit.audit_rows(events[1:-2])
    first,last=events[0],events[-3]
    inputs=cases.requests(name)
    plan=cases.plan(name)
    n=sum(q["limit"] for q in inputs)
    if (not first["prefix"] or first["batch"] or first["wire"] or not first["trace"]
            or first["window"]!="recycle-2" or first["event"]!="start"
            or first["binary"]+"  stream" not in data["compiler"]
            or first["weights"]!=base["weights"]["sha256"] or first["budget"]!=n
            or events[-2]["event"]!="released" or events[-1]["event"]!="closed" or events[-1]["status"]
            or any(r.get("reason","ok")!="ok" or r.get("zram_kib",0) for r in events)
            or len(item["replies"])!=len(inputs) or len(item["prompts"])!=len(inputs)
            or len(rows)!=n or len([e for e in events if e.get("event")=="task"])!=len(inputs)):
        raise ValueError("session identity or coverage")
    compare(name,item,rows,base)
    stats=traffic(events,rows)
    stats.update(meter.account(events,rows,item["outer_sectors"]))
    stats.update(setup_s=events[1]["seconds"],elapsed_s=events[-1]["elapsed"],
                 compute_s=sum(r["seconds"] for r in rows),cell_mC=last["cell_mC"],rsx_mC=last["rsx_mC"],
                 max_vram_kib=last["max_vram_kib"],peak_rss_kib=max(r["rss_kib"] for r in rows))
    prev=[]
    used=0
    for i,((idx,reset),query,prompt,reply) in enumerate(zip(plan,inputs,item["prompts"],item["replies"])):
        group=[r for r in rows if r["task"]==i]
        length=len(prompt)
        saved=cached_rows(prev,prompt,reset)
        if (not 1<=length<=64 or len(group)!=query["limit"] or
                any(type(t) is not int or not 0<=t<151936 for t in prompt)):
            raise ValueError("invalid prompt or generation")
        prev=prompt
        used+=len(group)
        for j,r in enumerate(group):
            inspect_step(r,base["pages_per_job"])
            if ((r["step"],r["prompt"],r["cached"],r["positions"],r["reset"])!=
                    (j,length,0 if j else saved,1 if j else length-saved,int(reset))):
                raise ValueError("incorrect reuse or position")
        if name.startswith("pair"):
            score=item["choices"][i]
            audit_scores(score)
            if score["top"]!=group[0]["id"] or length!=47:
                raise ValueError("selection changed")
            expected=score["text"]
        else:
            old=base["runs"]["decode" if name=="decode" else "sweep"]
            ref=[e for e in old["events"] if "step" in e and e["task"]==idx]
            if [r["id"] for r in group]!=[r["id"] for r in ref] or length!=ref[0]["prompt"]:
                raise ValueError("old result changed")
            expected=("1024" if not idx else "10") if name=="decode" else "1"
        if (reply["cached_prompt_tokens"]!=saved or reply["remaining"]!=n-used or
                reply["finish"]!=("eos" if group[-1]["id"] in (151645,151643) else "limit") or
                reply["text"]!=expected or not abs(reply["seconds"]-sum(r["seconds"] for r in group))<=1e-6):
            raise ValueError("invalid response")
    if name.startswith("pair"):
        cold,warm=(rows[:8],rows[8:]) if plan[1][1] else (rows[8:],rows[:8])
        if sum(r["cached"] for r in cold) or any(r["cached"]==0 for r in warm[1:]):
            raise ValueError("warming plan")
        stats.update(cold_s=sum(r["seconds"] for r in cold),warm_s=sum(r["seconds"] for r in warm),
                     saved=sum(r["cached"] for r in warm),cold_mib=sum(r["swapin"] for r in cold)/256,
                     warm_mib=sum(r["swapin"] for r in warm)/256)
        stats["speedup"]=stats["cold_s"]/stats["warm_s"]
    return stats

def quality(scores):
    expected=[r["expected"] for r in cases.tasks()]
    if len(scores)!=len(expected):
        raise ValueError("coverage")
    for r in scores:
        audit_scores(r)
    passed=[r["text"]==target for r,target in zip(scores,expected)]
    return dict(correct=sum(passed),both=sum(a and b for a,b in zip(passed[::2],passed[1::2])),
                a=sum(r["text"]=="A" for r in scores),margin=distribution(r["difference"] for r in scores))


def analyze(data):
    base=audit.read(ARCHIVE/"Q07-14/summary.json")
    compiler=data["compiler"]
    if (data["weights"]!=base["weights"] or set(data["runs"])!=set(cases.NAMES)
            or not (meter.FLAGS|{"-DCELL_PREFIX"})<=set(compiler[3].split())
            or DIGEST+"  quick_image" not in compiler or data["bf16"]["model"]!=data["weights"]["source"]
            or data["tasks"]!=cases.tasks()):
        raise ValueError("identity or experiment coverage")
    results={}
    stable={}
    for name in cases.NAMES:
        item=data["runs"][name]
        results[name]=check_run(name,item,data,base)
        if name.startswith("pair"):
            for j,(idx,_) in enumerate(cases.plan(name)):
                fingerprint=(item["prompts"][j],item["choices"][j],
                             *(item["step_hashes"][k][j] for k in UNITS))
                if stable.setdefault(idx,fingerprint)!=fingerprint:
                    raise ValueError("different results across pair order")
    scores=[stable[i][1] for i in range(8)]
    paired={k:distribution(r[k] for name,r in results.items() if name.startswith("pair"))
            for k in ("cold_s","warm_s","speedup","saved","cold_mib","warm_mib")}
    return dict(runs=results,paired=paired,ps3=quality(scores),bf16=quality(data["bf16"]["rows"]))


def collect(folders):
    import agent
    from tokenizers import Tokenizer
    blob=(agent.ask.MODEL/"tokenizer.json").read_bytes()
    if agent.digest(blob)!=agent.ask.TOKENIZER:
        raise ValueError("unexpected tokenizer")
    tok=Tokenizer.from_str(blob.decode())
    data=dict(compiler=(OUT/"packed-prefix/stream.compiler").read_text().splitlines(),
              weights=audit.read(audit.LIVE/"signed.json"),bf16=audit.read(OUT/"bf16.json"),
              tasks=cases.tasks(),
              runs={name:collect_run(name,folder,tok) for name,folder in zip(cases.NAMES,folders)})
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs=len(cases.NAMES),metavar="SESSION",help=", ".join(cases.NAMES))
    out=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    for k,r in out["summary"]["paired"].items():
        print(k,r["median"],r["sd"])
    print(out["summary"]["ps3"])
