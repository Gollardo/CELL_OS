"""Report strict and normalized accuracy, within-expression swaps, complementary
families and elapsed time. No label restriction is applied during generation."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
import audit
from prefetch_audit import ARCHIVE
from prefill_audit import UNITS, distribution
from quad_audit import repeat_hashes
from keeper_audit import traffic
import meter_audit as meter
from batch_audit import inspect_step
import choices_cases as cases
import prefix_cases as prefix

OUT=cases.OUT


def rates(outcomes):
    if len(outcomes)!=24:
        raise ValueError("coverage")
    return dict(correct=sum(outcomes),
                both=sum(all(outcomes[i:i+2]) for i in range(0,24,2)),
                families=sum(all(outcomes[i:i+4]) for i in range(0,24,4)))


def grade(source,answers):
    if len(answers)!=len(source) or len(answers)!=24:
        raise ValueError("unmatched answers")
    strict=[]
    normalized=[]
    invalid=first=0
    for target,raw in zip(source,answers):
        strict.append(raw==target["expected"])
        word=raw.strip().casefold()
        normalized.append(word==target["expected"].casefold())
        options=[label.casefold() for label in target["labels"]]
        invalid+=word not in options
        first+=word==options[0]
    return dict(strict=rates(strict),normalized=rates(normalized),
                normalized_invalid=invalid,normalized_first=first)


def marks(row):
    # A and B here mean the first and second options, whatever their strings.
    top=row["id"]
    if (len(row["candidate_ids"])!=2 or len(set(row["candidate_ids"]))!=2 or
            len(row["scores"])!=2 or any(type(i) is not int or not 0<=i<151936
                       for i in [*row["candidate_ids"],top]) or
            any(not math.isfinite(x) or x>row["top_score"] for x in row["scores"]) or
            not math.isfinite(row["top_score"])):
        raise ValueError("bad choice scores")
    if top in row["candidate_ids"] and row["scores"][row["candidate_ids"].index(top)]!=row["top_score"]:
        raise ValueError("candidate score mismatch")


def check_run(name,item,compiler,weights,pages):
    return check_fixed(item,compiler,weights,pages,cases.records(name[:-1]),cases.indices(name))


def check_fixed(item,compiler,weights,pages,expected,groups,*,fim=False):
    """Check one pass per group for Q09 paired chat and code insertion."""
    events=item["events"]
    count=len(groups)
    widths=[len(g) for g in groups]
    budget=sum(widths)
    if not widths or any(not 1<=n<=4 for n in widths):
        raise ValueError("invalid test groups")
    rows=[r for r in events if "step" in r]
    start,ready,end=events[0],events[2],events[-3]
    if (start["event"]!="start" or not start["trace"] or not start["batch"] or not start["wire"]
            or start["binary"]+"  stream" not in compiler or start["weights"]!=weights["sha256"]
            or start.get("fim",False)!=fim or start["budget"]!=budget or start["window"]!="recycle-2"
            or events[1]["event"]!="setup" or ready["event"]!="ready"
            or end["event"]!="end" or end["steps"]!=budget or events[-2]["event"]!="released"
            or events[-1]["event"]!="closed" or events[-1]["status"] or
            len(rows)!=count or len(item["replies"])!=count or len(item["choices"])!=budget or
            len(events)!=6+3*count):
        raise ValueError("coverage or executable")
    for e in events:
        if (e.get("reason","ok")!="ok" or e.get("max_vram_kib",0)>225280
                or e.get("min_available_kib",32768)<32768 or e.get("zram_kib",0) or
                not 1000<=e.get("cell_mC",1000)<70000 or not 1000<=e.get("rsx_mC",1000)<70000):
            raise ValueError("resource guard")
    for j,(row,indices,reply) in enumerate(zip(rows,groups,item["replies"])):
        pos=sum(widths[:j])
        n=widths[j]
        inspect_step(row,pages)
        after,done=events[4+j*3:6+j*3]
        if (events[3+j*3]!=row or row["task"]!=j or row["step"] or row["lanes"]!=list(range(n)) or
                len(row["ids"])!=n or len(row["lengths"])!=n or row["limits"]!=[1]*n or row["positions"]!=sum(row["lengths"]) or
                row["prompt"]!=row["positions"] or row["positions"]>128 or
                after["event"]!="account" or done["event"]!="task" or
                after["steps"]!=pos+n or done["steps"]!=after["steps"] or
                len(reply["answers"])!=n or reply["passes"]!=1 or reply["remaining"]!=budget-pos-n or
                reply["seconds"]!=row["seconds"] or reply["session_hdd_read"]!=done["hdd_read"] or
                reply["session_hdd_write"]!=done["hdd_write"]):
            raise ValueError("group or accounting")
        for lane,idx in enumerate(indices):
            r=item["choices"][pos+lane]
            result=reply["answers"][lane]
            marks(r)
            if (r["index"]!=idx or r["id"]!=row["ids"][lane] or r["labels"]!=expected[idx]["labels"]
                    or row["lengths"][lane]!=r["prompt"] or not 1<=r["prompt"]<=64
                    or r["text"]!=result["text"] or result["tokens"]!=1
                    or result["computed_s"]!=row["seconds"]
                    or result["finish"]!=("eos" if r["id"] in (151645,151643) else "limit")):
                raise ValueError("lane or response")
    for k,width in UNITS.items():
        v=item["vectors"][k]
        if (v["count"]!=budget*width or len(item["step_hashes"][k])!=budget or
                not 0<=v["max_rel"]<=.001 or not 0<=v["max_abs"]<math.inf or
                k=="logits" and v["max_abs"]>.01):
            raise ValueError("numerical comparison")
    result=traffic(events,rows)
    result.update(meter.account(events,rows,item["outer_sectors"],widths))
    result.update(compute_s=sum(r["seconds"] for r in rows),setup_s=events[1]["seconds"],
                  elapsed_s=events[-1]["elapsed"],cell_mC=end["cell_mC"],rsx_mC=end["rsx_mC"],
                  max_vram_kib=end["max_vram_kib"],peak_rss_kib=max(r["rss_kib"] for r in rows))
    return result


def analyze(data):
    base=audit.read(ARCHIVE/"Q07-15/summary.json")
    compiler=base["compiler"]["packed-wire"]
    old=audit.read(ARCHIVE/"Q07-14/summary.json")
    if data["weights"]!=base["weights"] or set(data["runs"])!=set(cases.sessions()):
        raise ValueError("coverage or weight identity")
    results={}
    for name in cases.sessions():
        results[name]=check_run(name,data["runs"][name],compiler,data["weights"],old["pages_per_job"])
    # These four inputs also passed through the single-lane Q07-16 engine.
    single=audit.read(ARCHIVE/"Q07-16/summary.json")
    common={single["tasks"][idx]["task"]:i for i,(idx,_) in enumerate(prefix.plan("pair0")[:8])}
    control=data["runs"]["letters0"]
    duplicate=0
    for i,r in enumerate(cases.records("letters")):
        if r["task"] in common:
            j=common[r["task"]]
            duplicate+=1
            single_run=single["runs"]["pair0"]
            source=single_run["choices"][j]
            now=control["choices"][i]
            if (source["top"]!=now["id"] or source["text"]!=now["text"] or
                    [source["a"],source["b"]]!=now["scores"] or any(
                    control["step_hashes"][k][i]!=single_run["step_hashes"][k][j] for k in UNITS)):
                raise ValueError("single-lane control mismatch")
    if duplicate!=4:
        raise ValueError("incomplete single-lane control")
    words={}
    tokens={}
    aggregate={}
    for mode in cases.MODES:
        src=cases.records(mode)
        if data["tasks"][mode]!=src:
            raise ValueError("task changed")
        names=[mode+str(i) for i in (0,1)]
        rows=[r for name in names for r in data["runs"][name]["choices"]]
        for row in rows:
            for word,tid in zip(row["labels"],row["candidate_ids"]):
                if words.setdefault(word,tid)!=tid or tokens.setdefault(tid,word)!=word:
                    raise ValueError("inconsistent tokenization")
            if tokens.setdefault(row["id"],row["text"])!=row["text"]:
                raise ValueError("changed generated text")
        for k in UNITS:
            if len({data["runs"][name]["vectors"][k]["reference"] for name in names})!=1:
                raise ValueError("reference mismatch")
        if [r["index"] for r in rows]!=list(range(24)):
            raise ValueError("wrong test order")
        score=grade(src,[r["text"] for r in rows])
        compute=sum(results[n]["compute_s"] for n in names)
        elapsed=sum(results[n]["elapsed_s"] for n in names)
        score.update(seconds=compute,elapsed_s=elapsed,input_tokens=sum(r["prompt"] for r in rows),
                     pair_times_s=distribution(r["seconds"] for n in names
                                    for r in data["runs"][n]["events"] if "step" in r),
                     correct_min=score["strict"]["correct"]*60/compute,
                     both_min=score["normalized"]["both"]*60/compute)
        aggregate[mode]=score
    return dict(runs=results,formats=aggregate,single_lane_match=duplicate)


def collect_run(name,folder,tok,encode):
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    rows=[r for r in events if "step" in r]
    mode=name[:-1]
    src=cases.records(mode)
    if audit.lines(OUT/f"{name}.input.jsonl")!=cases.requests(name):
        raise ValueError("request mismatch")
    flat=[dict(id=j,step=i) for r,indices in zip(rows,cases.indices(name))
          for i,j in zip(indices,r["ids"])]
    scores=np.fromfile(folder/"steps.logits",dtype=">f4").reshape(-1,151936)
    choices=[]
    for row,raw in zip(flat,scores):
        i=row["step"]
        opts=src[i]["labels"]
        candidates=[]
        for word in opts:
            tid,=tok.encode(word,add_special_tokens=False).ids
            candidates.append(tid)
        choices.append(dict(index=i,id=row["id"],text=tok.decode([row["id"]]),
                            labels=opts,prompt=len(encode(tok,src[i]["task"])),
                            candidate_ids=candidates,scores=[float(raw[t]) for t in candidates],
                            top_score=float(raw.max())))
    return dict(events=events,replies=audit.lines(OUT/f"{name}.output.jsonl"),choices=choices,
                step_hashes=repeat_hashes(folder,flat),vectors=audit.vectors(folder,flat,OUT/mode/"tasks"),
                outer_sectors=meter.outer_pair(OUT/f"outer-{name}.start",OUT/f"outer-{name}.end"))


def collect(folders):
    import agent
    from tokenizers import Tokenizer
    blob=(agent.ask.MODEL/"tokenizer.json").read_bytes()
    if agent.digest(blob)!=agent.ask.TOKENIZER:
        raise ValueError("unexpected tokenizer")
    tok=Tokenizer.from_str(blob.decode())
    data=dict(weights=audit.read(audit.LIVE/"signed.json"),
              tasks={mode:cases.records(mode) for mode in cases.MODES},
              runs={name:collect_run(name,folder,tok,agent.ask.encode)
                    for name,folder in zip(cases.sessions(),folders)})
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs=len(cases.sessions()),metavar="SESSION",help=", ".join(cases.sessions()))
    out=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    for mode,r in out["summary"]["formats"].items():
        print(mode,r["strict"],r["normalized"],r["seconds"],r["both_min"])
