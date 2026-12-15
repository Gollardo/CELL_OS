"""Audit one-token code insertion. Both scores come from the full-vocabulary PS3 head."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
import audit
from prefetch_audit import ARCHIVE
from prefill_audit import distribution
from quad_audit import repeat_hashes
import meter_audit as meter
import choices_audit as chat
import fim
import fim_cases as cases

OUT=cases.OUT


def rate(correct,seconds,total):
    if len(correct)!=12:
        raise ValueError("coverage")
    return dict(correct=sum(correct),families=sum(all(correct[i:i+2]) for i in range(0,12,2)),
                correct_min=sum(correct)*60/seconds,including_load_min=sum(correct)*60/total)


def choose(scores,labels):
    if len(scores)!=2 or not all(math.isfinite(x) for x in scores):
        raise ValueError("invalid candidate scores")
    # Abstain if tied, independent of the order of the candidates.
    if scores[0]==scores[1]:
        return None
    return labels[int(scores[1]>scores[0])]


def grade(item,src,metrics):
    generated=[]
    ranked=[]
    gaps=[]
    known={}
    ids={}
    if len(item["choices"])!=len(src):
        raise ValueError("coverage")
    for row,t in zip(item["choices"],src):
        chat.marks(row)
        labels=t["labels"]
        scores=row["scores"]
        ref=row["reference_scores"]
        if (row["labels"]!=labels or len(ref)!=2 or not all(math.isfinite(x) for x in ref)
                or max(abs(a-b) for a,b in zip(ref,scores))>item["vectors"]["logits"]["max_abs"]
                or choose(ref,labels)!=choose(scores,labels)):
            raise ValueError("candidate ranking differs from NumPy")
        for word,tid in zip(labels,row["candidate_ids"]):
            if known.setdefault(word,tid)!=tid or ids.setdefault(tid,word)!=word:
                raise ValueError("inconsistent candidate mapping")
        if ids.setdefault(row["id"],row["text"])!=row["text"]:
            raise ValueError("inconsistent response text")
        predicted=choose(scores,labels)
        expected=t["expected"]
        if row["ranked"]!=predicted or choose(scores[::-1],labels[::-1])!=predicted:
            raise ValueError("inconsistent ranking")
        generated.append(row["text"]==expected)
        ranked.append(predicted==expected)
        gaps.append(abs(scores[1]-scores[0]))
    args=(metrics["compute_s"],metrics["elapsed_s"])
    return dict(greedy=rate(generated,*args),two=rate(ranked,*args),
                absolute_margin=distribution(gaps),
                input_tokens=sum(r["prompt"] for r in item["choices"]),
                times_s=distribution(r["seconds"] for r in item["events"] if "step" in r))


def analyze(data):
    base=audit.read(ARCHIVE/"Q07-15/summary.json")
    compiler=base["compiler"]["packed-wire"]
    old=audit.read(ARCHIVE/"Q07-14/summary.json")
    if (data["weights"]!=base["weights"] or set(data["runs"])!=set(cases.MODES)
            or data["tasks"]!={m:cases.records(m) for m in cases.MODES}
            or data["markers"]!=dict(fim.MARKERS)):
        raise ValueError("task coverage or weights")
    summary={}
    lengths=None
    for mode in cases.MODES:
        src=cases.records(mode)
        item=data["runs"][mode]
        groups=[list(range(i,i+4)) for i in (0,4,8)]
        r=chat.check_fixed(item,compiler,data["weights"],old["pages_per_job"],src,groups,fim=True)
        layout=[q["prompt"] for q in item["choices"]]
        if lengths is not None and layout!=lengths:
            raise ValueError("prompt length control")
        lengths=layout
        r.update(grade(item,src,r))
        summary[mode]=r
    return summary


def collect_run(mode,folder,tok):
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    if audit.lines(OUT/f"{mode}.input.jsonl")!=cases.groups(mode):
        raise ValueError("unknown input sequence")
    rows=[dict(id=j,step=i) for i,j in enumerate(j for r in events if "ids" in r for j in r["ids"])]
    ref=OUT/mode/"tasks"
    vectors=audit.vectors(folder,rows,ref)
    logits=np.fromfile(folder/"steps.logits",dtype=">f4").reshape(-1,151936)
    expected=np.fromfile(ref.with_suffix(".logits"),dtype=">f4").reshape(-1,151936)
    choices=[]
    for i,(r,t) in enumerate(zip(rows,cases.records(mode))):
        candidates=cases.tokens(tok,t)
        scores=[float(logits[i,j]) for j in candidates]
        choices.append(dict(index=i,id=r["id"],text=tok.decode([r["id"]]),
                            labels=t["labels"],prompt=len(fim.encode(tok,cases.request(t))),
                            candidate_ids=candidates,scores=scores,
                            reference_scores=[float(expected[i,j]) for j in candidates],
                            top_score=float(logits[i].max()),ranked=choose(scores,t["labels"])))
    return dict(events=events,replies=audit.lines(OUT/f"{mode}.output.jsonl"),choices=choices,
                step_hashes=repeat_hashes(folder,rows),vectors=vectors,
                outer_sectors=meter.outer_pair(OUT/f"outer-{mode}.start",OUT/f"outer-{mode}.end"))


def collect(folders):
    import agent
    from tokenizers import Tokenizer
    blob=(agent.ask.MODEL/"tokenizer.json").read_bytes()
    if agent.digest(blob)!=agent.ask.TOKENIZER:
        raise ValueError("unexpected tokenizer")
    tok=Tokenizer.from_str(blob.decode())
    data=dict(weights=audit.read(audit.LIVE/"signed.json"),markers=dict(fim.MARKERS),
              tasks={m:cases.records(m) for m in cases.MODES},
              runs={m:collect_run(m,f,tok) for m,f in zip(cases.MODES,folders)})
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs=len(cases.MODES),metavar="SESSION",help=", ".join(cases.MODES))
    out=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(out,indent=2,allow_nan=False)+"\n")
    for mode,r in out["summary"].items():
        print(mode,r["greedy"],r["two"],r["compute_s"],r["outer_read"])
