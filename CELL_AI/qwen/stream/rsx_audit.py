"""RSX diagnostics during inference. A miss requests an entire driver cache line.
The result is the driver's requested payload, not a physical bus counter."""
import argparse
import json
import math
from pathlib import Path
import audit
from prefetch_audit import ARCHIVE
from prefill_audit import distribution
from quad_audit import check,metrics
from keeper_audit import traffic,collect_run
import meter_audit as meter
from stage import BUILD

OUT=BUILD.parent/"q801"
SERIES=("control","decode","sweep","live")
BINS={"control":"3e9cdc454cec6c11bcbd0afad4cd0f3687706aaadb209d80351c65cd8cffe307",
      "prefetch":"6f7e03934f1746979fe9f58269392e19755a640fddba4f4b118f6827d3213d98"}
CACHE=256<<10
PAGE=4096


def inventory(lines):
    expected=("Linux 6.18.67-cell-ai-wifi ppc64","0 ps3fb","/dev/fb0 character special file",
              "absent /dev/dri","absent /dev/dri/card0","absent /dev/dri/renderD128",
              "absent /dev/ps3gpu","absent /dev/ps3rsx","/dev/ps3vram block special file",
              "absent /dev/nvidia0","ps3fb","1920,1080","32","ps3vram","CONFIG_PPC_PS3=y",
              "CONFIG_PS3_VRAM=m","# CONFIG_PCI is not set","# CONFIG_DRM is not set",
              "CONFIG_FB=y","CONFIG_FB_PS3=y","/dev/ps3vram 250876 200","/dev/zram0 131068 100")
    keys=[x.partition(":")[0] for x in lines[-3:-1]]
    if (lines[:-3]!=list(expected) or keys!=["hit","miss"] or
            not all(x.partition(":")[2].isdecimal() for x in lines[-3:-1]) or
            len(lines[-1].split())!=17 or any(not x.isdecimal() for x in lines[-1].split())):
        raise ValueError("unexpected graphics or swap inventory")


def measure(r):
    hits,misses=r["rsx_hits"],r["rsx_misses"]
    if (any(type(x) is not int or x<0 for x in (hits,misses)) or not r["swapin"] or
            not misses or hits+misses!=r["swapin"]+r["swapout"] or not 0<r["rsx_sample_s"]<1 or
            not math.isfinite(r["seconds"]) or not 0<r["head"]<r["seconds"]):
        raise ValueError("unexpected ps3vram activity or timing")
    requested=misses*CACHE
    return dict(misses=misses,hit_fraction=hits/(hits+misses),requested_mib=requested/(1<<20),
                swapin_mib=r["swapin"]*PAGE/(1<<20),miss_to_in=requested/(r["swapin"]*PAGE),
                sampling_us=r["rsx_sample_s"]*1e6,
                head_fraction=r["head"]/r["seconds"],
                head_only_limit=r["seconds"]/(r["seconds"]-r["head"]))


def policy(name):
    if name=="control":
        return "decode","resident",None
    return name,meter.RECYCLE.window,meter.RECYCLE.policy


def analyze(data):
    inventory(data["platform"])
    base=audit.read(ARCHIVE/"Q07-14/summary.json")
    if data["weights"]!=base["weights"] or set(data["runs"])!=set(SERIES) or data["cache_bytes"]!=CACHE:
        raise ValueError("wrong weights or coverage")
    result={}
    for name in SERIES:
        item=data["runs"][name]
        series,window,checker=policy(name)
        kind="control" if name=="control" else "prefetch"
        expected=BINS[kind]
        compiler=data["compiler"][kind]
        events=item["events"]
        start=events[0]
        flags=set(compiler[3].split())
        wanted={"-DCELL_KEEPER","-DCELL_RSX_STATS","-DCELL_METER","-DCELL_PACKED=2"}
        if (not start["rsx_stats"] or start["binary"]!=expected or start["weights"]!=data["weights"]["sha256"]
                or expected+"  stream" not in compiler or not wanted<=flags
                or ("-DCELL_LEAD" in flags)!=(name!="control") or meter.DIGEST+"  quick_image" not in compiler
                or any(x.get("zram_kib",0) or not 1000<=x.get("cell_mC",1000)<70000
                       or not 1000<=x.get("rsx_mC",1000)<70000 for x in events)):
            raise ValueError("wrong binary, device or flags")
        rows=check(events,series,base["pages_per_job"],window,checker)
        previous=base["runs"][series]
        if item["step_hashes"]!=previous["step_hashes"] or item["vectors"]!=previous["vectors"]:
            raise ValueError("changed logits, states or reference")
        stats=metrics(events,series,rows)
        stats.update(traffic(events,rows))
        stats.update(meter.account(events,rows,item["outer_sectors"]))
        focus=[r for r in rows if r["step"]==1] if series=="decode" else rows
        readings=[measure(r) for r in rows]
        measured=[measure(r) for r in focus]
        stats["cache"]={k:distribution(r[k] for r in measured) for k in measured[0]}
        stats.update(hits=sum(r["rsx_hits"] for r in rows),misses=sum(r["rsx_misses"] for r in rows),
                     requested_mib=sum(r["requested_mib"] for r in readings),
                     steps=len(rows),cache_write_steps=sum(r["swapout"]>0 for r in rows))
        if series=="live":
            meter.confirm_replies(data["replies"],audit.read(ARCHIVE/"Q07-08/summary.json"),rows)
        result[name]=stats
    return result


def collect(sessions):
    pages=audit.read(ARCHIVE/"Q07-14/summary.json")["pages_per_job"]
    runs={}
    for name,folder in zip(SERIES,sessions):
        series,window,checker=policy(name)
        item=collect_run(folder,series,pages,window,checker)
        key="control-decode" if name=="control" else name
        item["outer_sectors"]=meter.outer_pair(OUT/f"outer-{key}.start",OUT/f"outer-{key}.end")
        runs[name]=item
    data=dict(platform=(OUT/"platform.txt").read_text().splitlines(),cache_bytes=CACHE,
              weights=audit.read(audit.LIVE/"signed.json"),
              compiler={k:(OUT/d/"stream.compiler").read_text().splitlines() for k,d in
                        (("prefetch","packed-rsx"),("control","packed-rsx-control"))},
              replies=audit.lines(OUT/"meter-live.jsonl"),runs=runs)
    data["summary"]=analyze(data)
    return data


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("sessions",type=Path,nargs=len(SERIES),metavar="SESSION",help=", ".join(SERIES))
    data=collect(p.parse_args().sessions)
    (OUT/"summary.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    for name,r in data["summary"].items():
        print(name,r["misses"],r["requested_mib"],r["cache"]["miss_to_in"]["median"])
