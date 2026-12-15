"""Audit Q07-06 traces from the PS3 without storing raw model output in Git."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import statistics as st
import tempfile
import audit
from prefetch_audit import ARCHIVE, ANSWER, schedule
from stage import BUILD

OUT=BUILD.parent/"q706"
LENGTHS=[18,25,32,47,64]
BATCH={"control":0,"scalar":1,"shared":2,"tile":3,"tile-reg":4}
# Matrix entries per prompt position, excluding the vocabulary projection.
MAC=24*(2*896*896+2*128*896+3*4864*896)
TIMERS=("seconds","cpu","body","head","unpack","pageout","io","prepare_s")
UNITS={"logits":151936,"hidden":24*896}


def distribution(values):
    values=list(values)
    return dict(n=len(values),median=st.median(values),min=min(values),max=max(values),
                sd=st.stdev(values) if len(values)>1 else None)


def inspect_loop(asm):
    """Count static instructions, including the back edge, not executed cycles."""
    loops=[]
    for block in re.findall(r"^[0-9a-f]+ <\.tile8[^>]*>:\n([\s\S]+?)\n\n",asm,re.M):
        for m in re.finditer(r"bdnz\s+([0-9a-f]+) ",block):
            fragment=block[block.index(m[1]+":"):m.end()]
            counts=Counter(line.split()[5] for line in fragment.splitlines() if len(line.split())>=6)
            if counts["vaddfp"]==32 and counts["vmaddfp"]==32:
                loops.append(dict(counts))
    if len(loops)!=1:
        raise ValueError("unrecognized VMX loop")
    return loops[0]


def check(events,series,pages):
    start=events[0]
    if series=="repeat":
        prompts=[18]*9
        ids=ANSWER+[16]*4
        task_steps=[5,6,7,8,9]
    elif series=="first3":
        prompts=[18]*7
        ids=ANSWER+[16]*2
        task_steps=[5,6,7]
    elif series=="last2":
        prompts=[18]*2
        ids=[16]*2
        task_steps=[1,2]
    elif series=="sweep":
        prompts=LENGTHS
        ids=[16]*5
        task_steps=list(range(1,6))
    else:
        raise ValueError("unknown series")
    if (start["event"]!="start" or not start["trace"] or start["budget"]!=len(ids)
            or start["window"]!="pages-384" or events[-1]["event"]!="closed"
            or events[-1]["status"]!=0 or events[-2]["event"]!="released"
            or events[-3]["event"]!="end" or events[-3]["steps"]!=len(ids)):
        raise ValueError("unexpected run or release")
    rows=audit.audit_rows(events[1:-2])
    if ([x["steps"] for x in events if x.get("event")=="task"]!=task_steps
            or [r["prompt"] for r in rows]!=prompts or [r["id"] for r in rows]!=ids):
        raise ValueError("wrong prompt or greedy selection")
    plan=(len(pages),sum(min(384,n) for n in pages),min(384,max(pages)))
    for r in rows:
        if (r["bytes"] or r["zone_mib"]!=192 or r["replay"] or r["ahead"]!=1
                or r["page_cap"]!=384 or tuple(r[k] for k in ("jobs","touches","largest"))!=plan
                or min(r["swapin"],r["swapout"])<0 or r["floor_kib"]<32768
                or not all(math.isfinite(r[k]) and r[k]>=0 for k in TIMERS)):
            raise ValueError("invalid page budget, timer or memory")
    end,release=events[-3:-1]
    if (end["logical"] or end["hdd_read"]>=32<<20 or end["hdd_write"]>=16<<20
            or release["read"]<end["hdd_read"] or release["write"]<end["hdd_write"]
            or any(x.get("zram_kib",0)>8192 for x in events)
            or any(x.get("reason","ok")!="ok" for x in events)):
        raise ValueError("guard or disk accounting")
    return rows


def checked_rows(item,series,pages,mode):
    if mode=="scalar" and series=="repeat":
        return check(item["events"],"first3",pages)+check(item["more"],"last2",pages)
    if "more" in item:
        raise ValueError("unexpected extra session")
    return check(item["events"],series,pages)


def metrics(events,rows,extra=None):
    first=[x for x in rows if not x["step"]]
    result=dict(min_available_kib=events[-3]["min_available_kib"],
        peak_rss_kib=max(x["rss_kib"] for x in rows),setup_s=events[1]["seconds"],
        total_s=events[-1]["elapsed"],hdd_read=events[-2]["read"],hdd_write=events[-2]["write"])
    if extra is not None:
        result["min_available_kib"]=min(result["min_available_kib"],extra[-3]["min_available_kib"])
        result["hdd_read"]+=extra[-2]["read"]
        result["hdd_write"]+=extra[-2]["write"]
        result["total_s"]+=extra[-1]["elapsed"]
        result["setup_s"]+=extra[1]["seconds"]
    if len(first)==len(rows):
        result["curve"]=[dict(prompt=x["prompt"],ttft_s=x["seconds"],body_s=x["body"],
            input_tps=x["prompt"]/x["seconds"],gflops=x["prompt"]*2*MAC/1e9/x["body"])
            for x in first]
    else:
        result["timers"]={k:distribution(x[k] for x in first) for k in TIMERS}
        result["ttft_s"]=result["timers"]["seconds"]["median"]
        result["input_tps"]=18/result["ttft_s"]
        result["gflops"]=18*2*MAC/1e9/result["timers"]["body"]["median"]
        result["answer_s"]=sum(x["seconds"] for x in rows[:5])
        result["decode_tps"]=4/sum(x["seconds"] for x in rows if x["step"])
    return result

def analyze(data):
    pages=data["pages_per_job"]
    if len(pages)!=125 or any(n<=0 for n in pages) or sum(pages)>192*256:
        raise ValueError("invalid layout")
    if set(data["runs"])!={"repeat","sweep"}:
        raise ValueError("missing series")
    result={}
    for series,runs in data["runs"].items():
        if "control" not in runs or len(runs)<2:
            raise ValueError("missing controls")
        control=runs["control"]
        result[series]={}
        for mode,item in runs.items():
            events=item["events"]
            compiler=data["compiler"][mode]
            if (events[0]["binary"]+"  stream" not in compiler or
                    events[0]["weights"]!=data["weights"]["sha256"] or
                    [v for v in compiler[3].split() if v.startswith("-DCELL_BATCH=")]!=
                    ([f"-DCELL_BATCH={BATCH[mode]}"] if BATCH[mode] else [])):
                raise ValueError("unverified executable")
            if "more" in item and any(item["more"][0][k]!=events[0][k] for k in ("binary","weights")):
                raise ValueError("split session mismatch")
            rows=checked_rows(item,series,pages,mode)
            for name,size in UNITS.items():
                v=item["vectors"][name]
                old=control["vectors"][name]
                if (v["count"]!=size*len(rows) or not 0<=v["max_rel"]<=.001
                        or not math.isfinite(v["max_abs"]) or (name=="logits" and v["max_abs"]>.01)
                        or v["sha256"]!=old["sha256"] or v["reference"]!=old["reference"]):
                    raise ValueError("trace mismatch")
            result[series][mode]=metrics(events,rows,item.get("more"))
    base=result["repeat"]["control"]
    for row in result["repeat"].values():
        row["speedup"]=base["ttft_s"]/row["ttft_s"]
        row["body_speedup"]=base["timers"]["body"]["median"]/row["timers"]["body"]["median"]
    return result


def collect(folders):
    pages=schedule(audit.read(BUILD/"pack.json")["pieces"])
    data=dict(pages_per_job=pages,weights=audit.read(audit.LIVE/"signed.json"),
              compiler={},loops={},runs={"repeat":{},"sweep":{}})
    parts={}
    for folder in folders:
        events=audit.lines(folder/"events.jsonl")
        events[0].pop("pid",None)
        series="sweep" if events[0]["budget"]==5 else "repeat"
        modes=[]
        for mode in BATCH:
            build=BUILD.parent/"q705" if mode=="control" else OUT/mode
            if (build/"stream").is_file() and audit.sha((build/"stream").read_bytes())==events[0]["binary"]:
                modes.append(mode)
                data["compiler"][mode]=(build/"stream.compiler").read_text().splitlines()
                if mode.startswith("tile"):
                    data["loops"][mode]=inspect_loop((build/"stream.asm").read_text())
        if len(modes)!=1 or modes[0] in data["runs"][series]:
            raise ValueError("unknown or duplicate binary")
        if modes[0]=="scalar" and series=="repeat":
            budget=events[0]["budget"]
            if budget not in (7,2) or budget in parts:
                raise ValueError("invalid scalar segment")
            parts[budget]=(events,folder)
            if len(parts)<2:
                continue
            item=dict(events=parts[7][0],more=parts[2][0])
            rows=checked_rows(item,series,pages,"scalar")
            with tempfile.TemporaryDirectory(dir=OUT) as tmp:
                for name in UNITS:
                    path="steps."+name
                    (Path(tmp)/path).write_bytes(b"".join((parts[n][1]/path).read_bytes() for n in (7,2)))
                item["vectors"]=audit.vectors(Path(tmp),rows,BUILD.parent/"q704/tasks")
            data["runs"][series]["scalar"]=item
            continue
        rows=check(events,series,pages)
        ref=OUT/"tasks" if series=="sweep" else BUILD.parent/"q704/tasks"
        vectors=audit.vectors(folder,rows,ref,series=="sweep")
        data["runs"][series][modes[0]]=dict(events=events,vectors=vectors)
    if len(parts)==1:
        raise ValueError("missing scalar segment")
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs="+")
    report=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for mode,s in report["summary"]["repeat"].items():
        print(mode,s["timers"]["seconds"],"speedup",round(s["speedup"],4))
    for mode,s in report["summary"]["sweep"].items():
        print(mode,[round(c["ttft_s"],4) for c in s["curve"]])
