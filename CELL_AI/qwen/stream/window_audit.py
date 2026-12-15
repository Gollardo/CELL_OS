"""Audit Q07-04 with measured swap counters and bit-exact replay checks."""
import argparse
import json
from pathlib import Path
import statistics as st
import audit
from stage import BUILD

OUT=BUILD.parent/"q704"
MODES=["192","184","176","184-next"]


def mode(row):
    return str(row["zone_mib"])+("-next" if row["ahead"] else "")


def verify(events):
    if (events[0]["event"]!="start" or (events[0]["window"]=="replay" and not events[0]["trace"]) or
            events[-1]["event"]!="closed" or events[-1]["status"]!=0 or
            events[-2]["event"]!="released"):
        raise ValueError("incomplete session")
    rows=audit.audit_rows(events[1:-2])
    end=events[-3]
    if (end["logical"] or end["hdd_read"]>=32<<20 or end["hdd_write"]>=16<<20 or
            end["steps"]>events[0]["budget"] or any(x["bytes"] for x in rows) or
            any(e.get("zram_kib",0)>8192 for e in events)):
        raise ValueError("budget or swap")
    for x in rows:
        if (x["floor_kib"]<32768 or x["swapin"]<0 or x["swapout"]<0 or
                mode(x) not in MODES or x["prepare_s"]<0):
            raise ValueError("invalid step")
    return rows


def summary(events):
    rows=verify(events)
    if (len(rows)!=21 or rows[0]["step"] or mode(rows[0])!="192" or
            any(not x["replay"] or x["task"] or x["prompt"]!=18 for x in rows) or
            len(set(r["id"] for r in rows[1:]))!=1):
        raise ValueError("wrong replay")
    groups={m:[] for m in MODES}
    for i in range(1,len(rows),4):
        batch=rows[i:i+4]
        if sorted(mode(r) for r in batch)!=sorted(MODES):
            raise ValueError("unbalanced round")
        for r in batch:
            groups[mode(r)].append(r)
    result={}
    for m,g in groups.items():
        seconds=[x["seconds"] for x in g]
        b="184" if m=="184-next" else "192"
        paired=[x["seconds"]-y["seconds"] for x,y in zip(groups[b],g)]
        result[m]=dict(median=st.median(seconds),low=min(seconds),high=max(seconds),
            sd=st.stdev(seconds),tps=1/st.median(seconds),base=b,
            gain=st.median(x["seconds"] for x in groups[b])/st.median(seconds)-1,
            wins=sum(delta>0 for delta in paired),paired_s=st.median(paired),
            available_kib=min(x["floor_kib"] for x in g),rss_kib=max(x["rss_kib"] for x in g),
            inputs_mib=st.median(x["swapin"] for x in g)/256,
            outputs_mib=st.median(x["swapout"] for x in g)/256,
            times={k:st.median(x[k] for x in g) for k in ("io","unpack","body","head","pageout")})
    return result

def session(folder,pilot=False):
    events=audit.lines(folder/"events.jsonl")
    start=events[0]
    start.pop("pid",None)
    compiler=((OUT/"pilot" if pilot else OUT)/"stream.compiler").read_text().splitlines()
    if (start["binary"]+"  stream" not in compiler or
            start["weights"]!=audit.read(audit.LIVE/"signed.json")["sha256"]):
        raise ValueError("unexpected binary or weights")
    result=dict(events=events,compiler=compiler)
    if pilot:
        if (events[-1].get("status")!=3 or events[-2].get("reason")!="memory" or
                events[-2]["min_available_kib"]>=32768):
            raise ValueError("not the interrupted pilot")
        return result
    rows=verify(events)
    if start["window"]=="replay":
        result["summary"]=summary(events)
        # The binary compares all repeats with the first decode using memcmp.
        # Only the two distinct positions are spooled into tmpfs and transferred.
        rows=rows[:2]
        ref=audit.LIVE/"neg64"
        live=False
    else:
        if any(x["replay"] or mode(x)!=start["window"] for x in rows):
            raise ValueError("wrong production mode")
        ref=OUT/"tasks"
        tasks=audit.read(ref.with_suffix(".json"))
        spec=audit.lines(Path(__file__).with_name("window_tasks.jsonl"))
        if len(tasks)!=len(spec) or sum(e.get("event")=="task" for e in events)!=len(tasks):
            raise ValueError("task count")
        replies=audit.lines(OUT/"replies.jsonl")
        if len(replies)!=len(tasks):
            raise ValueError("answer count")
        for idx,t in enumerate(tasks):
            rs=[r for r in rows if r["task"]==idx]
            answer=replies[idx]
            if (not rs or len(rs)!=len(t["ids"]) or
                    (start["trace"] and [r["id"] for r in rs]!=t["ids"]) or
                    answer["text"]!=t["text"] or answer["finish"]!=("eos" if t["eos"] else "limit") or
                    abs(answer["seconds"]-sum(x["seconds"] for x in rs))>1e-6 or
                    any(r["prompt"]!=t["prompt"] for r in rs) or
                    any(t[k]!=v for k,v in spec[idx].items())):
                raise ValueError("unexpected prompt or answer")
            t.pop("ids")
            t.update(seconds=sum(x["seconds"] for x in rs),first=rs[0]["seconds"],
                     exact=t["text"]==t["expected"] and t["eos"])
        result.update(tasks=tasks,replies=replies,metrics=audit.metrics(rows))
        live=True
    if start["trace"]:
        result["vectors"]=audit.vectors(folder,rows,ref,live)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--pilot",type=Path)
    p.add_argument("--replay",type=Path,required=True)
    p.add_argument("--tasks",type=Path)
    args=p.parse_args()
    replay=session(args.replay)
    report=dict(revision="a38fe88",replay=replay)
    if args.pilot:
        report.update(pilot_revision="9cafbb4",pilot=session(args.pilot,True))
    if args.tasks:
        report["live"]=session(args.tasks)
        if replay["events"][0]["binary"]!=report["live"]["events"][0]["binary"]:
            raise ValueError("different builds")
    (OUT/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for m,values in replay["summary"].items():
        print(m,values)
    if args.tasks:
        print("live",report["live"]["metrics"])
