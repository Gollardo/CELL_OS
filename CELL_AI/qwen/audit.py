"""Audit PS3 trials against the independent NumPy vectors and collect timing data."""
from pathlib import Path
import argparse
import json
import statistics
import check

MODES=("scalar","optimized","spu")
ROOT=Path(__file__).resolve().parents[1]
MODEL="f9523886352217ded3aeeef552b381af79d568c6d49a4b9e423288cea56b0a44"
TRUNK=24*(2*896**2+2*128*896+3*4864*896)
VOCAB=151936*896


def stats(xs):
    return dict(median=statistics.median(xs),min=min(xs),max=max(xs),
                sd=statistics.stdev(xs) if len(xs)>1 else None,n=len(xs))


def snapshot(folder,base):
    def lines(suffix):
        return (folder/(base+suffix)).read_text().splitlines()
    s={k:int(v) for k,v in (line.split() for line in lines(""))}
    s["errors"]=int(lines(".errors")[0])
    s["spu"]=lines(".spu")
    s["disk"]=lines(".disk")
    if len(s["spu"])!=6 or any(not r.startswith("idle ") for r in s["spu"]):
        raise ValueError("unexpected SPU state")
    return s


def measure(run):
    a=run["steps"]
    first=a[0]
    later=a[1:]
    if not later:
        raise ValueError("need a decode interval")
    def mean(key):
        return statistics.mean(r[key] for r in later)
    t=mean("seconds")
    ttft=first["seconds"]+first["setup"]
    total=ttft+t*len(later)
    out=dict(decode_tps=1/t,ttft_s=ttft,total_s=total,prefill_tps=first["prompt"]/ttft,
             cpu_pct=sum(r["cpu"] for r in a)*100/total,peak_kib=max(r["rss_kib"] for r in a),
             prefill_body_s=first["body"],mac_gflops=2*(TRUNK+VOCAB)/(1e9*t),
             head_gflops=2*VOCAB/(1e9*mean("head")),body_gflops=2*TRUNK/(1e9*mean("body")),
             head_share_pct=100*mean("head")/t,read_share_pct=100*mean("io")/t)
    for k in ("seconds","head","body","unpack","io","head_unpack","head_io","cpu"):
        out["decode_"+k]=mean(k)
    out["decode_other"]=t-sum(mean(k) for k in ("head","body","unpack","io"))
    return out


def audit(data):
    ref=data["reference"]
    if data["rounds"]<1 or data["modes"] not in (list(MODES),["spu","expanded"]):
        raise ValueError("unexpected series")
    modes=data["modes"]
    if [r["mode"] for r in data["runs"]]!=[modes[(i+j)%len(modes)] for i in range(data["rounds"]) for j in range(len(modes))]:
        raise ValueError("incorrect rotation")
    if ref["sha256"]!=MODEL or data["x86"]["logits"]["reference_sha256"]!=data["reference_logits"]:
        raise ValueError("unexpected model or reference")
    n=len(ref["output"])
    results={}
    for mode in data["modes"]:
        seq=[r for r in data["runs"] if r["mode"]==mode]
        if [r["round"] for r in seq]!=list(range(1,data["rounds"]+1)):
            raise ValueError("unmatched runs")
        for r in seq:
            if [x["id"] for x in r["steps"]]!=ref["output"] or len(r["steps"])!=n:
                raise ValueError("bad output")
            for key,width in (("logits",151936),("hidden",24*896)):
                item=r[key]
                if (item["count"]!=width*n or item["max_relative_l2"]>check.REL_LIMIT or
                        item["reference_sha256"]!=data["x86"][key]["reference_sha256"] or
                        (key=="logits" and item["max_abs"]>check.ABS_LIMIT) or
                        item["sha256"]!=seq[0][key]["sha256"]):
                    raise ValueError("unstable or incorrect vectors")
            if any(r["steps"][i]["step"]!=i or r["steps"][i]["prompt"]!=len(ref["input"]) for i in range(n)):
                raise ValueError("different prompt")
            if r["before"]["oom_kill"]!=r["after"]["oom_kill"] or r["before"]["errors"]!=r["after"]["errors"]:
                raise ValueError("kernel error")
            if r["metrics"]!=measure(r):
                raise ValueError("different metrics")
        results[mode]={k:stats([r["metrics"][k] for r in seq]) for k in seq[0]["metrics"]}
    # Each worker count must preserve all hidden states. An altered unpacker
    # must also preserve every SPU logit, including its rounding pattern.
    if len({r["hidden"]["sha256"] for r in data["runs"]})!=1:
        raise ValueError("different layer states")
    for group in (("scalar","optimized"),("spu","expanded")):
        if len({r["logits"]["sha256"] for r in data["runs"] if r["mode"] in group})>1:
            raise ValueError("bit mismatch within a numerical backend")
    return results


def collect(root,rounds,rev,kind="baseline"):
    modes=MODES if kind=="baseline" else ("spu","expanded")
    ref=json.loads((root/"reference.json").read_text())
    if list(map(int,(root/"input.ids").read_text().split()))!=ref["input"]:
        raise ValueError("different prompt")
    package={k:h for h,k in (v.split() for v in (root/"manifest.sha256").read_text().splitlines())}
    if set(package)!=set(modes)|{"input.ids"} or any(check.digest(root/k)!=h for k,h in package.items()):
        raise ValueError("different files")
    x86=check.check(root,root,"steps","x86.jsonl")
    data=dict(revision=rev,package=package,reference=ref,reference_logits=check.digest(root/"numpy.logits"),
              thresholds=dict(max_abs_logits=check.ABS_LIMIT,max_relative_l2=check.REL_LIMIT),
              compiler=(root/"compiler.txt").read_text().splitlines(),x86=x86,
              rounds=rounds,modes=list(modes),runs=[])
    for i in range(rounds):
        folder=root/f"round-{i+1}"/"results"
        host=(folder/"host").read_text().splitlines()
        if data.setdefault("host",host)!=host or "ppc64" not in host[0]:
            raise ValueError("platform changed")
        for mode in modes[i%len(modes):]+modes[:i%len(modes)]:
            run=check.check(root,folder,mode,mode+".jsonl")
            run.update(mode=mode,round=i+1,before=snapshot(folder,mode+".before"),
                       after=snapshot(folder,mode+".after"))
            run["metrics"]=measure(run)
            data["runs"].append(run)
    data["stats"]=audit(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("rounds",type=int,choices=range(1,6))
    p.add_argument("--root",type=Path,default=ROOT/"build/qwen-coder")
    p.add_argument("--revision",default="591c876")
    p.add_argument("--kind",choices=("baseline","expand"),default="baseline")
    a=p.parse_args()
    data=collect(a.root,a.rounds,a.revision,a.kind)
    for mode,stats_ in data["stats"].items():
        print(mode,{k:round(v["median"],6) for k,v in stats_.items() if k in
            ("decode_tps","ttft_s","total_s","peak_kib","decode_head","decode_io","decode_unpack","decode_body")})
    (a.root/"summary.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
