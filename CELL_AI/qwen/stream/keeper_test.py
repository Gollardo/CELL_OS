"""Verify the bounded 8 MiB immutable-page probe with the standard PS3 guards."""
import argparse
import hashlib
import json
import statistics as st
from stage import BUILD
from quad_test import run_tmpfs

OUT=BUILD.parent/"q709"


def check(events):
    if (len(events)!=122 or events[-2]["event"]!="end" or events[-2]["reason"]!="ok"
            or events[-1]["event"]!="released" or events[-2]["logical"]
            or events[-2]["hdd_read"]>=8<<20 or events[-2]["hdd_write"]>=8<<20
            or events[-2]["zram_kib"]!=0 or events[-2]["min_available_kib"]<32768
            or events[-2]["max_vram_kib"]>225280
            or not 0<=events[-2]["hdd_read"]<=events[-1]["read"]<8<<20
            or not 0<=events[-2]["hdd_write"]<=events[-1]["write"]<8<<20
            or min(events[-2]["cell_mC"],events[-2]["rsx_mC"])<1000
            or max(events[-2]["cell_mC"],events[-2]["rsx_mC"])>=70000):
        raise ValueError("invalid run")
    rows=events[:-2]
    groups=(0,160,164,176)
    want=[(size,i,k,r) for size in groups for i in range(5) for k in (i%2,1-i%2) for r in range(3)]
    if [(r["reserve"],r["index"],r["keep"],r["n"]) for r in rows]!=want:
        raise ValueError("bad schedule")
    if any(r["event"]!="pass" or min(r["swapin"],r["swapout"])<0 or r["avail"]<32768
           or not 0<r["read_s"]<35 or not 0<r["evict_s"]<35 for r in rows):
        raise ValueError("invalid counters")
    return {str(size):{str(k):{key:st.median(r[key] for r in rows if r["keep"]==k and r["reserve"]==size)
            for key in ("read_s","evict_s","swapin","swapout")} for k in (0,1)} for size in groups}


def run():
    manifest=(OUT/"keeper.sha256").read_text().splitlines()
    expected={name:digest for digest,name in (r.split() for r in manifest)}
    if set(expected)!={"keeper","tests/keeper.c","qwen/stream/keeper.h","qwen/stream/guard.h"}:
        raise ValueError("unexpected sources")
    for f,sha in expected.items():
        path=OUT/f if f=="keeper" else BUILD.parents[1]/f
        if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:
            raise ValueError("test binary or sources changed")
    events=run_tmpfs((OUT/"keeper").read_bytes(),expected["keeper"])
    stats=check(events)
    print(stats,events[-2:])
    (OUT/"probe.json").write_text(json.dumps(dict(manifest=manifest,events=events,summary=stats),
                                           indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",action="store_true")
    args=p.parse_args()
    if args.run:
        run()
    else:
        print(check(json.loads((OUT/"probe.json").read_text())["events"]))
