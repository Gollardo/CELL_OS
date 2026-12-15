"""Cross-check a normal request without persisted prompts, token IDs or tensors."""
import json
from pathlib import Path
import sys
import audit
from batch_audit import OUT, ARCHIVE, meter, inspect_step, traffic


def verify(data):
    archive=audit.read(ARCHIVE/"Q07-15/summary.json")
    prev=audit.read(ARCHIVE/"Q07-14/summary.json")
    events=data["events"]
    rows=[r for r in events if "step" in r]
    if (events[0]["trace"] or not events[0]["batch"] or events[0].get("wire")
            or any("id" in r or "ids" in r or "pid" in r for r in events)
            or events[0]["binary"]+"  stream" not in archive["compiler"]["packed-multi"]
            or events[0]["weights"]!=archive["weights"]["sha256"]
            or len(rows)!=5 or events[-3]["steps"]!=12 or events[-1]["status"]!=0
            or events[-2]["event"]!="released" or events[-3]["event"]!="end"
            or any(e.get("reason","ok")!="ok" for e in events)):
        raise ValueError("unexpected live session")
    expected=archive["runs"]["pair0"]["replies"][-1]
    reference=[r for r in archive["runs"]["pair0"]["events"] if r.get("task")==4 and "step" in r]
    reply=data["reply"]
    for row,ref in zip(rows,reference):
        inspect_step(row,prev["pages_per_job"])
        if any(row[k]!=ref[k] for k in ("lanes","positions","step","lengths","limits")):
            raise ValueError("changed active lanes")
    if (reply["passes"]!=5 or reply["remaining"] or len(reply["answers"])!=4
            or abs(sum(r["seconds"] for r in rows)-reply["seconds"])>1e-6):
        raise ValueError("incomplete reply")
    for item,want in zip(reply["answers"],expected["answers"]):
        if (any(item[k]!=want[k] for k in ("text","tokens","finish")) or
                abs(sum(r["seconds"] for r in rows[:item["tokens"]])-item["computed_s"])>1e-6):
            raise ValueError("changed live answer")
    stats=traffic(events,rows)
    stats.update(meter.account(events,rows,data["outer_sectors"],[len(r["lanes"]) for r in rows]))
    stats.update(compute_s=reply["seconds"],setup_s=events[1]["seconds"],elapsed_s=events[-1]["elapsed"])
    return stats


def collect(folder):
    events=audit.lines(folder/"events.jsonl")
    events[0].pop("pid",None)
    if {p.name for p in folder.iterdir()}!={"events.jsonl"}:
        raise ValueError("unexpected session files")
    reply,=audit.lines(OUT/"plain.output.jsonl")
    data=dict(events=events,reply=reply,outer_sectors=meter.outer_pair(OUT/"outer-plain.start",OUT/"outer-plain.end"))
    data["summary"]=verify(data)
    return data


if __name__=="__main__":
    data=collect(Path(sys.argv[1]))
    (OUT/"plain.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    print(data["summary"])
