"""Fixed-sequence forward timings. Keep these out of the decode rankings."""
from datetime import datetime, timezone
import math
import re
import report


def analyze(row):
    times=row["forward_s"]
    if len(times)!=256 or any(not math.isfinite(t) or t<=0 for t in times):
        raise ValueError("invalid forward timings")
    if row["maxrss_kib"]<=0:
        raise ValueError("invalid peak memory")
    rates=[64/sum(times[i:i+64]) for i in range(0,256,64)]
    return dict(positions_s=256/sum(times), last_over_first=rates[3]/rates[0],
                **{f"window_{i+1}":r for i,r in enumerate(rates)})



# Counts per position for the pinned 6-layer / 6-head Transformer.
CALLS={"dense":24,"classifier":1,"scores":36,"softmax":36,"values":36,"other":25}


def window_timings(row):
    """Average ms/position at disjoint boundaries, with outer-clock reconciliation."""
    if len(row["windows"])!=4:
        raise ValueError("missing stage windows")
    stats=[]
    for i,w in enumerate(row["windows"]):
        if w["positions"]!=64 or set(w)!={"positions",*CALLS}:
            raise ValueError("unexpected stages")
        ms={}
        for name,calls in CALLS.items():
            sec=w[name]["s"]
            if w[name]["calls"]!=64*calls or not math.isfinite(sec) or sec<=0:
                raise ValueError("invalid stage "+name)
            ms[name]=1000*sec/64
        total=1000*sum(row["forward_s"][i*64:(i+1)*64])/64
        if sum(ms.values())>total+0.00001 or sum(ms.values())<0.99*total:
            raise ValueError("stage timers do not cover the forward pass")
        ms.update(total=total,gemv=ms["dense"]+ms["classifier"],
                  attention=ms["scores"]+ms["softmax"]+ms["values"])
        stats.append(ms)
    return stats


def profile_windows(rows):
    runs=[window_timings(row) for row in rows]
    return dict(unit="ms/position",
                windows=[report.aggregate(list(w)) for w in zip(*runs)],
                last_minus_first=report.aggregate([{k:r[-1][k]-r[0][k] for k in r[0]}
                                                   for r in runs]))


def paired_rates(previous,candidate):
    if not previous or len(previous)!=len(candidate):
        raise ValueError("unmatched context repeats")
    by_metric={}
    for key in ["positions_s","window_1","window_2","window_3","window_4"]:
        a,b=([r[key] for r in rows] for rows in (previous,candidate))
        ratios=[y/x for x,y in zip(a,b)]
        by_metric[key]=dict(median_ratio=report.stats(b)["median"]/report.stats(a)["median"],
                            paired_ratios=ratios,stats=report.stats(ratios),
                            wins=sum(v>1 for v in ratios),ties=sum(v==1 for v in ratios),
                            ranges_overlap=max(a)>=min(b) and max(b)>=min(a))
    return by_metric


def verify_context(data):
    if data["session_before"]["oom_kill"]!=data["session_after"]["oom_kill"]:
        raise ValueError("OOM")
    for name,rows in data["series"].items():
        if len(rows)!=5:
            raise ValueError("incomplete replay "+name)
        for i,row in enumerate(rows,1):
            try:
                report.check_cache(row,"warm")
                expected=data.get("spu_checks") if name in ("spu1","spu2","spu3","spu4","spu5","spu6","spu6p","spu6q","spu6b") else data["reference_checks"]
                if not expected or row["checks"]!=expected:
                    raise ValueError("logit checks")
                analyze(row)
                if row["major"] or any(row["after"][k]!=row["before"][k]
                                       for k in ("pswpin","pswpout","oom_kill")):
                    raise ValueError("paging during replay")
            except ValueError as exc:
                raise ValueError(f"{i}-{name}-warm: {exc}") from exc
    if "stages" in data["series"] and data["traces"]["stages"]!=data["trace256"]:
        raise ValueError("instrumented trace")


def collect(folder,dest,names,offload=None):
    result=report.metadata(folder)
    checks=(folder/"replay.checks").read_text().splitlines()
    if len(checks)!=4 or any(not re.fullmatch("[a-f0-9]{16}",s) for s in checks):
        raise ValueError("invalid reference")
    result.update(id=dest.name,collected_utc=datetime.now(timezone.utc).isoformat(),
                  controller=(dest/"controller.txt").read_text().strip(),
                  environment=(dest/"host.txt").read_text().splitlines(),
                  session_before=report.snapshot(dest/"before"),
                  session_after=report.snapshot(dest/"after"),
                  reference_checks=checks,windows=[[i,i+63] for i in range(0,256,64)],
                  metric="positions/s in forward only, fixed ID replay, warm",
                  series={},stats={})
    for name in names:
        rows=[]
        for i in range(1,6):
            path=dest/f"{i}-{name}-warm"
            row=report.read(path/"ppe.json")
            row.update(report.read(path/"usage.json"))
            row["checks"]=(path/"ppe.logits").read_text().splitlines()
            for phase in ("before","after"):
                row[phase]=report.snapshot(path/phase)
            rows.append(row)
        result["series"][name]=rows
    if offload:
        result["offload"]=offload
        checks=result["series"][names[2]][0]["checks"]
        target=offload["checks"][0]["digest"]
        if len(checks)!=4 or checks[-1]!=target or not all(re.fullmatch("[0-9a-f]{16}",s) for s in checks):
            raise ValueError("invalid SPU rolling checksum")
        result["spu_checks"]=checks
    if "stages" in names:
        result["traces"]={"stages":(dest/"stages.sha").read_text().split()[0]}

    # Keep every completed observation on a failed check, never aggregate
    # a subset. Run validation before adding calculated fields to rows.
    try:
        verify_context(result)
        if "stages" in names:
            result["profile"]=profile_windows(result["series"]["stages"])
    except ValueError as exc:
        rejected=dict(result,status="rejected",reason=str(exc))
        rejected.pop("stats")
        report.write(dest/"rejected.json",rejected)
        raise
    for name,rows in result["series"].items():
        for row in rows:
            row.update(analyze(row))
        result["stats"][name]=report.aggregate(rows)
        print(name,[round(result["stats"][name][f"window_{i}"]["median"],3) for i in range(1,5)])
    if len(names)>1:
        stable="spu6p" if "spu6b" in names else "class8" if offload and "spu1" in names else names[-2]
        if "spu2" in names:
            stable="spu6b"
        result["roles"]=dict(baseline=names[0],stable=stable,candidate=names[-1] if "spu2" not in names else "spu5")
        result["comparison"]={v:paired_rates(result["series"][v],result["series"][names[-1]])
                              for v in names[:-1]}
    report.write(dest/"summary.json",result)
