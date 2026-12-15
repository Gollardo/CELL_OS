"""Audit isolated Q07-05 PS3 processes and reproduce the decode statistics."""
import argparse
import json
from pathlib import Path
import statistics as st
import audit
from stage import BUILD

OUT=BUILD.parent/"q705"
ARCHIVE=BUILD.parents[1]/"benchmarks/accelerator"
CAPS=("0","all","128","256","384")
ANSWER=[16,15,17,19,151645]
PROBE=[16]+[15]*5


def schedule(pieces):
    """Independently count page starts in the eligible, packed tensor ranges."""
    offset=0
    pages=[]
    for i,(_,n,matrix) in enumerate(pieces):
        size=n//64*34 if matrix else 2*n
        stop=min(offset+size,192<<20)
        if i and offset<stop and size>=128<<10:
            pages.append(len(range(-(-offset//4096)*4096,stop,4096)))
        offset+=size
    if offset!=262560000 or min(pages)<=0:
        raise ValueError("unexpected signed64 layout")
    return pages


def check(events,mode,pages):
    first=events[0]
    if (mode not in CAPS or first["event"]!="start" or first["window"]!="probe-"+mode
            or first["budget"]!=11 or not first["trace"] or
            events[-1]["event"]!="closed" or events[-1]["status"]!=0 or
            events[-2]["event"]!="released" or events[-3]["event"]!="end"):
        raise ValueError("incomplete or unexpected run")
    rows=audit.audit_rows(events[1:-2])
    if (len(rows)!=11 or [r["steps"] for r in events if r.get("event")=="task"]!=[5,11]
            or [r["id"] for r in rows]!=ANSWER+PROBE):
        raise ValueError("unexpected output")
    limit=-1 if mode=="all" else int(mode)
    counts=pages if limit<0 else [min(x,limit) for x in pages]
    plan=(len(pages) if limit else 0,sum(counts),max(counts))
    for i,r in enumerate(rows):
        if (r["prompt"]!=18 or r["zone_mib"]!=192 or r["bytes"] or
                r["ahead"]!=int(bool(limit)) or r["page_cap"]!=limit or
                r["task"]!=int(i>=5) or r["replay"]!=r["task"] or
                r["step"]!=(i-5 if i>=5 else i)):
            raise ValueError("wrong mode or position")
        if tuple(r[k] for k in ("jobs","touches","largest"))!=plan:
            raise ValueError("unverified page budget")
        if min(r["swapin"],r["swapout"])<0 or r["floor_kib"]<32768:
            raise ValueError("memory guard")
    end=events[-3]
    if (end["logical"] or end["hdd_read"]>=32<<20 or end["hdd_write"]>=16<<20
            or end["steps"]!=11 or any(r.get("zram_kib",0)>8192 for r in events)
            or events[-2]["read"]<end["hdd_read"] or events[-2]["write"]<end["hdd_write"]):
        raise ValueError("invalid disk or swap accounting")
    return rows


def metrics(events,mode,pages):
    rows=check(events,mode,pages)
    fixed=rows[6:]
    times=[x["seconds"] for x in fixed]
    median=st.median(times)
    return dict(answer_s=sum(x["seconds"] for x in rows[:5]),first_s=rows[0]["seconds"],
        decode_s=st.mean(r["seconds"] for r in rows[1:5]),
        fixed_s=median,min_s=min(times),max_s=max(times),sd_s=st.stdev(times),tps=1/median,
        min_available_kib=events[-3]["min_available_kib"],
        peak_rss_kib=max(x["rss_kib"] for x in rows),touches=rows[0]["touches"],
        jobs=rows[0]["jobs"],largest=rows[0]["largest"],
        in_mib=st.median(r["swapin"] for r in fixed)/256,
        out_mib=st.median(r["swapout"] for r in fixed)/256,
        components={k:st.median(r[k] for r in fixed) for k in ("cpu","io","unpack","pageout","body","head")})


def analyze(data):
    runs=data["runs"]
    if not {"0","all"}.issubset(runs) or len(runs)<3:
        raise ValueError("need baseline, full and limited prefetch")
    pages=data["pages_per_job"]
    if (len(pages)!=data["jobs"] or min(pages)<=0 or
            sum(pages)>192*256 or data["control_sha256"]!=data["prior_sha256"] or
            data["compiler"][3:]!=data["rebuilt_compiler"][3:]):
        raise ValueError("invalid build or layout")
    out={}
    for mode,item in runs.items():
        events=item["events"]
        if (events[0]["binary"]+"  stream" not in data["compiler"] or
                events[0]["weights"]!=data["weights"]["sha256"]):
            raise ValueError("inconsistent builds")
        for k,unit in (("logits",151936),("hidden",24*896)):
            v=item["vectors"][k]
            if (v["count"]!=7*unit or v["max_rel"]>.001 or
                    (k=="logits" and v["max_abs"]>.01) or
                    v["sha256"]!=runs["0"]["vectors"][k]["sha256"]):
                raise ValueError("numerical mismatch")
        out[mode]=metrics(events,mode,pages)
    for result in out.values():
        result["gain"]=out["0"]["fixed_s"]/result["fixed_s"]-1
        result["headroom_mib"]=result["min_available_kib"]/1024-32
    return out


def collect(folders):
    pages=schedule(audit.read(BUILD/"pack.json")["pieces"])
    previous=audit.read(ARCHIVE/"Q07-04/summary.json")["replay"]
    result=dict(revision="278decc",prior_revision="4b972a3",
        prior_sha256=previous["events"][0]["binary"],
        control_sha256=audit.sha((OUT/"control.stream").read_bytes()),
        weights=audit.read(audit.LIVE/"signed.json"),
        compiler=(OUT/"stream.compiler").read_text().splitlines(),
        rebuilt_compiler=(OUT/"rebuilt/stream.compiler").read_text().splitlines(),
        pages_per_job=pages,jobs=len(pages),runs={})
    if ((OUT/"stream").read_bytes()!=(OUT/"rebuilt/stream").read_bytes()
            or audit.sha((OUT/"stream").read_bytes())+"  stream" not in result["compiler"]
            or audit.sha((OUT/"rebuilt/control.stream").read_bytes())!=result["prior_sha256"]):
        raise ValueError("unreproduced executable")
    for folder in folders:
        events=audit.lines(folder/"events.jsonl")
        events[0].pop("pid",None)
        mode=events[0]["window"].removeprefix("probe-")
        if mode in result["runs"]:
            raise ValueError("duplicate session")
        rows=check(events,mode,pages)
        # First answer and two distinct positions in the second request.
        # Device memcmp checks the four remaining equal positions.
        vectors=audit.vectors(folder,rows[:7],audit.LIVE/"neg64")
        for k,unit in (("logits",151936),("hidden",24*896)):
            raw=(folder/("steps."+k)).read_bytes()
            if (raw[:2*unit*4]!=raw[5*unit*4:] or
                    audit.sha(raw[:2*unit*4])!=previous["vectors"][k]["sha256"]):
                raise ValueError("prefix differs from Q07-04 or second request")
        result["runs"][mode]=dict(events=events,vectors=vectors)
    result["summary"]=analyze(result)
    return result


def verify_live(data,live):
    events=live["events"]
    head=events[0]
    mode=head["window"].removeprefix("pages-")
    if (head["window"]!="pages-"+mode or head["trace"] or head["budget"]!=12
            or head["binary"]+"  stream" not in data["compiler"]
            or head["weights"]!=data["weights"]["sha256"] or events[-1]["status"]!=0
            or events[-2]["event"]!="released" or events[-3]["logical"]!=0
            or events[-3]["hdd_read"]>=32<<20 or events[-3]["hdd_write"]>=16<<20):
        raise ValueError("invalid agent session")
    rows=audit.audit_rows(events[1:-2])
    if len(rows)!=12 or sum(x.get("event")=="task" for x in events)!=4:
        raise ValueError("missing responses")
    base=data["runs"][mode]["events"][3]
    for r in rows:
        if (r["bytes"] or r["replay"] or r["floor_kib"]<32768 or "id" in r or
                any(r[k]!=base[k] for k in ("zone_mib","page_cap","ahead","jobs","touches","largest"))):
            raise ValueError("wrong page plan in live session")
    prior=audit.read(ARCHIVE/"Q07-04/summary.json")["live"]
    if len(live["replies"])!=len(prior["replies"]):
        raise ValueError("reply count")
    for i,(r,prev) in enumerate(zip(live["replies"],prior["replies"])):
        group=[x for x in rows if x["task"]==i]
        if (any(r[k]!=prev[k] for k in ("text","finish","remaining")) or
                not group or group[0]["prompt"]!=prior["tasks"][i]["prompt"] or
                abs(sum(x["seconds"] for x in group)-r["seconds"])>1e-6):
            raise ValueError("different answer or timing")
    return audit.metrics(rows)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs="+")
    p.add_argument("--live",type=Path)
    args=p.parse_args()
    report=collect(args.sessions)
    if args.live:
        events=audit.lines(args.live/"events.jsonl")
        events[0].pop("pid",None)
        live=dict(events=events,replies=audit.lines(OUT/"replies.jsonl"))
        live["metrics"]=verify_live(report,live)
        report["live"]=live
        print("live",live["metrics"])
    (OUT/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    for mode,stat in report["summary"].items():
        print(mode,stat)
