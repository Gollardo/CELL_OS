"""Strict result validation and aggregation. CPU, cache and backend stay separate."""
from collections import defaultdict
from datetime import datetime, timezone
from html import escape
import json
import math
from pathlib import Path
import runpy
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
compare = runpy.run_path(str(ROOT/"tests/compare.py"))["compare"]
HISTORY = ROOT/"benchmarks/2026-12-13"
GEMV = {"qkv","wo","w1_w3","w2","classifier"}
SHAPES = {"dim":288,"hidden":768,"layers":6,"vocab":32000,"context":256}
MACS = 6*(4*288**2 + 3*288*768) + 32000*288


def read(path):
    return json.loads(path.read_text())


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+"\n")


def stats(values):
    if not values or not all(math.isfinite(x) for x in values):
        raise ValueError("missing or nonfinite observation")
    return dict(n=len(values), median=statistics.median(values), min=min(values),
                max=max(values), spread=max(values)-min(values), sd=statistics.pstdev(values))


def aggregate(rows):
    if not rows or any(set(row)!=set(rows[0]) for row in rows):
        raise ValueError("inconsistent records")
    return {k:stats([r[k] for r in rows]) for k,x in rows[0].items()
            if isinstance(x,(int,float)) and k not in ("seed","temperature","spus")}


def profile(row):
    s = row["stages_s"]
    if (row["calls"] != 68 or len(s)!=12 or not GEMV<=s.keys()
            or any(t<=0 or not math.isfinite(t) for t in s.values())):
        raise ValueError("incomplete profile")
    total = sum(s.values())
    dense = sum(s[k] for k in sorted(GEMV))
    return dict(s, forward_s=total, gemv_pct=100*dense/total,
                classifier_pct=100*s["classifier"]/total,
                gemv_gflops=2*68*MACS/dense/1e9, weights_gbs=4*68*MACS/dense/1e9)


def check_cache(usage, expected):
    for k in ("model","tokenizer"):
        n = usage[k+"_pages"]
        hot = usage[k+"_hot"]
        if expected not in ("cold","warm") or n<=0 or hot != (0 if expected=="cold" else n):
            raise ValueError(f"{expected} not confirmed for {k}: {hot}/{n}")


def check_metrics(row):
    control = read(HISTORY/"run1.json")
    for k in ("prompt","seed","temperature","prompt_tokens","generated","ids","nonfinite"):
        if control[k] != row[k]:
            raise ValueError("different "+k)
    for k in ("maxrss_kib","load_s","ttft_s","wall_s","prefill_s","decode_s",
              "prefill_tps","decode_tps","cpu_percent"):
        if not math.isfinite(row[k]) or row[k]<=0:
            raise ValueError("bad metric "+k)
    if not math.isclose(63/row["decode_s"],row["decode_tps"],rel_tol=0.00002):
        raise ValueError("decode interval")
    if not math.isclose(5/row["prefill_s"],row["prefill_tps"],rel_tol=0.00002):
        raise ValueError("prefill interval")


def micro(rows):
    groups=defaultdict(list)
    for r in rows:
        key=(r["op"], r["threads"], r["bytes"], r["cols"])
        groups[key].append(r)
    result={}
    if len(groups)!=18:
        raise ValueError("expected 18 microbenchmarks")
    for key, series in groups.items():
        if sorted(r["sample"] for r in series)!=list(range(1,6)):
            raise ValueError("missing micro samples")
        if len({r["check"] for r in series})!=1 or min(r["value"] for r in series)<=0:
            raise ValueError("invalid micro results")
        result["/".join(map(str,key))]=stats([r["value"] for r in series])
    roof={}
    for t in (1,2):
        bw=result[f"read/{t}/16777216/0"]["median"]
        gemv=result[f"gemv/{t}/36864000/288"]["median"]
        for op in ("scalar","vmx"):
            fp=result[f"{op}/{t}/256/0"]["median"]
            roof[f"{op}/{t}"]={"compute_gflops":fp, "read_gbs":bw,
                "knee_flop_byte":fp/bw, "gemv_estimate_gflops":min(fp,0.5*bw),
                "scalar_gemv_measured_gflops":gemv}
    return result,roof


def snapshot(path):
    return {key:int(value) for key,value in
            (line.split() for line in path.read_text().splitlines())}


def paired_decode(control, candidate):
    # Both series are in round order, even when execution order rotates.
    if len(control)!=len(candidate) or not control:
        raise ValueError("unmatched rounds")
    a,b=([r["decode_tps"] for r in rows] for rows in (control,candidate))
    ratios=[y/x for x,y in zip(a,b)]
    return dict(ratios=ratios, stats=stats(ratios),
                wins=sum(r>1 for r in ratios), ties=sum(r==1 for r in ratios),
                ranges_overlap=max(a)>=min(b) and max(b)>=min(a))


def store_report(dest, result, series):
    result["series"] = series
    result["stats"] = {name:aggregate(rows) for name,rows in series.items()}
    for name in series:
        if "/ref/" not in name:
            continue
        platform,_,cache=name.split("/")
        for other in series:
            if other==name or other.split("/")[::2]!=[platform,cache]:
                continue
            a,b=[result["stats"][k]["decode_tps"] for k in (name,other)]
            result.setdefault("comparison",{})[other] = {
                "baseline":name, "median_ratio":b["median"]/a["median"],
                "ranges_overlap":a["max"]>=b["min"] and b["max"]>=a["min"]}
            stable=result.get("roles",{}).get("stable","ref")
            key=f"{platform}/{stable}/{cache}"
            result["comparison"][other]["ratio_to_stable"]=b["median"]/result["stats"][key]["decode_tps"]["median"]
            if platform=="PS3" and other!=key:
                result["comparison"][other]["paired_to_stable"]=paired_decode(series[key],series[other])
    write(dest/"summary.json",result)
    plot(dest/"summary.svg",series)


def metadata(folder):
    flags=folder/"options.txt"
    return {"build":read(folder/"source.json"),
            "variant_options":flags.read_text().splitlines() if flags.exists() else None,
            "toolchain":(folder/"compiler.txt").read_text().splitlines(),
            "hashes":(folder/"manifest.sha256").read_text().splitlines(),
            "inputs":(ROOT/"scripts/target.sha256").read_text().splitlines(),
            "shape":SHAPES,"gemv_macs_per_position":MACS,
            "trace256":(folder/"ref-256.sha").read_text().split()[0]}


def verify_residency(dest, names, meta, rounds=5, warm_only=False):
    """Preserve all collected observations when cold/warm preconditions fail."""
    records, failures = {}, []
    for name in names:
        for mode in (["warm"] if warm_only or name=="profile" else ["cold","warm"]):
            for i in range(1,rounds+1):
                d = dest/f"{i}-{name}-{mode}"
                usage = read(d/"usage.json")
                try:
                    check_cache(usage,mode)
                except ValueError as exc:
                    failures.append(f"{d.name}: {exc}")
                records[d.name] = dict(metrics=read(d/"ppe.json"), usage=usage,
                                       before=snapshot(d/"before"), after=snapshot(d/"after"))
    if failures:
        reason = " / ".join(failures)
        write(dest/"rejected.json", dict(meta,status="rejected",reason=reason,records=records))
        raise ValueError(reason)


def summarize(folder, dest, names):
    report=metadata(folder)
    report.update(id=dest.name, collected_utc=datetime.now(timezone.utc).isoformat(),
                  environment=(dest/"host.txt").read_text().splitlines())
    if (dest/"controller.txt").exists():
        report["controller"]=(dest/"controller.txt").read_text().strip()
    report["roles"]={"baseline":"ref","stable":names[1] if len(names)>2 else "ref",
                     "candidate":names[-1] if len(names)>1 else None}
    for key in ("before","after"):
        if (dest/key).exists():
            report["session_"+key]=snapshot(dest/key)
        if (dest/("spu."+key)).exists():
            report["spu_"+key]=(dest/("spu."+key)).read_text().splitlines()
    report["traces"]={name:(dest/(name+".sha")).read_text().split()[0]
                      for name in names if name!="profile"}
    verify_residency(dest,names,report)
    series={}
    profiles=[]
    for name in names:
        if name!="profile" and (dest/(name+".sha")).read_text().split()[0]!=report["trace256"]:
            raise ValueError("activation trace "+name)
        for cache in (["warm"] if name=="profile" else ["cold","warm"]):
            batch=[]
            for n in range(1,6):
                d=dest/f"{n}-{name}-{cache}"
                compare(folder/"reference",d/"ppe")
                row=read(d/"ppe.json")
                check_metrics(row)
                usage=read(d/"usage.json")
                check_cache(usage,cache)
                before,after=(snapshot(d/k) for k in ("before","after"))
                if before.keys()!=after.keys() or after["oom_kill"]!=before["oom_kill"]:
                    raise ValueError("OOM or swap device list changed")
                for k,v in before.items():
                    row["start_"+k]=v
                    row["delta_"+k]=after[k]-v
                row.update(usage)
                batch.append(row)
                if name=="profile":
                    profiles.append(profile(read(d/"profile.json")))
            series[f"PS3/{name}/{cache}"]=batch
    if profiles:
        report["profile"]=profiles
        report["profile_stats"]=aggregate(profiles)
        raw=[json.loads(line) for line in (dest/"micro.jsonl").read_text().splitlines()]
        report["micro"],report["roofline"]=micro(raw)
        report["micro_samples"]=raw
    store_report(dest,report,series)
    if profiles:
        from roofline import draw
        draw(dest/"summary.json")


def builder(folder):
    report=metadata(folder)
    series={}
    for variant in ["ref","profile",*report["build"]["variants"]]:
        rows=[]
        for i in range(1,6):
            p=folder/f"native-{variant}-{i}"
            row=read(p.with_suffix(".json"))
            check_metrics(row)
            for ext in (".txt",".logits"):
                if p.with_suffix(ext).read_bytes()!=(folder/("reference"+ext)).read_bytes():
                    raise ValueError(f"native {variant} {ext}")
            rows.append(row)
        series[f"x86_64/{variant}/default"]=rows
    for v in report["build"]["variants"]:
        if (folder/f"{v}-256.sha").read_text().split()[0]!=report["trace256"]:
            raise ValueError("256 step trace")
    report["profile"]=[profile(read(folder/f"native-profile-{i}.stages")) for i in range(1,6)]
    report["profile_stats"]=aggregate(report["profile"])
    if (folder/"qemu-profile.stages").exists():
        report["qemu970_single_profile"]=profile(read(folder/"qemu-profile.stages"))
    store_report(folder,report,series)


def plot(path, series):
    """SVG without plotting dependencies. Whiskers cover the full observed range."""
    items=[(k,v) for k,v in series.items() if v]
    if not items:
        raise ValueError("no measurements")
    charts=[("Генерация · токенов/с",[(k,stats([r["decode_tps"] for r in v])) for k,v in items]),
            ("Пиковый RSS · МиБ",[(k,stats([r["maxrss_kib"]/1024 for r in v])) for k,v in items])]
    # Accept individual backend / cache series for future SPU jobs.
    for key,rows in items:
        buckets=defaultdict(list)
        for r in rows:
            if r.get("spus",0) in range(1,7):
                buckets[r["spus"]].append(r["decode_tps"])
        if buckets:
            charts.append((key+" · токенов/с по числу SPU",
                           [(f"{n} SPU",stats(buckets[n])) for n in sorted(buckets)]))
    height=85+sum(72+37*len(values) for _,values in charts)
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="950" height="{height}" viewBox="0 0 950 {height}">',
         '<rect width="100%" height="100%" fill="#10212a"/>',
         '<g font-family="system-ui,sans-serif" fill="#ecf2f1" font-size="15">',
         '<text x="24" y="33" font-weight="bold" font-size="20">CELL.ACCELERATOR</text>',
         '<text x="24" y="57" fill="#b9c9cc">Медиана и диапазон от минимума до максимума</text>']
    y=98
    for title,values in charts:
        out.append(f'<text x="24" y="{y}" font-weight="bold">{escape(title)}</text>')
        scale=355/max(v["max"] for _,v in values)
        for label,s in values:
            y+=37
            a=299+scale*s["min"]
            b=299+scale*s["max"]
            out.extend([f'<text x="24" y="{y}">{escape(label)}</text>',
                        f'<rect x="299" y="{y-13}" width="{s["median"]*scale}" height="14" fill="#40bbac"/>',
                        f'<path d="M{a},{y-6} H{b} M{a},{y-14}v16 M{b},{y-14}v16" stroke="#ffe0a6" stroke-width="2"/>',
                        f'<text x="675" y="{y}">{s["median"]:.3f}  [{s["min"]:.3f} – {s["max"]:.3f}] · n={s["n"]}</text>'])
        y+=72
    path.write_text("\n".join(out+["</g></svg>\n"]))


def paired(path):
    data=read(path)
    if len(data["rounds"])!=6:
        raise ValueError("need six interleaved pairs")
    series={}
    for variant in ["ref","rows4"]:
        rows=[r[variant] for r in data["rounds"]]
        for row in rows:
            check_metrics(row)
        series["x86_64/"+variant+"/paired"]=rows
    data["order"]=[list(r) for r in data.pop("rounds")]
    if data["order"]!=[["ref","rows4"],["rows4","ref"]]*3:
        raise ValueError("invalid run order")
    data["paired_ratios"]=[y["decode_tps"]/x["decode_tps"] for x,y in zip(*series.values())]
    dest=path.parent/"paired"
    dest.mkdir(exist_ok=True)
    data["build"]=read(path.parent/"source.json")["commit"]
    store_report(dest,data,series)


if __name__=="__main__":
    path=Path(sys.argv[1])
    if path.name=="paired.json":
        paired(path)
    else:
        builder(path)
