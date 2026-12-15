"""Audit the short locality test. Read requests are inferred from cache misses."""
import json
import audit
from meter import Meter
from meter_audit import outer_pair
from prefill_audit import distribution
from prefetch_audit import ARCHIVE
import vram_probe as probe

OUT=probe.OUT
MODES=("touch","populate","linear","strided")
SIZE=16<<20
PAGES=4096
CACHE=256<<10
BINARY="31e6391b7da6e651a5c7ae7af5ee5b71aeb9862200dbc57775842a9643c772c8"


def analyze(data):
    events=data["events"]
    ready,end,released=events[0],events[-2],events[-1]
    if (data["binary"]!=BINARY or data["compiler"][2]!=probe.FLAGS or
            data["compiler"][3]!=BINARY+"  probe" or data["cache_bytes"]!=CACHE
            or len(events)!=43 or [e["event"] for e in (ready,end,released)]!=["ready","end","released"]
            or end["steps"]!=20 or ready["steps"]!=0 or end["vram_kib"]>=24576 or
            end["pswpin"]!=20*PAGES or ready["pswpin"]!=0 or ready["pswpout"]!=PAGES
            or end["pswpout"]!=PAGES or end["task_read"]!=20*SIZE or end["task_write"]
            or released["read"]>=8<<20 or released["write"]>=8<<20):
        raise ValueError("coverage, identity or traffic")
    meter=Meter()
    for e in events:
        meter.observe(e)
        if "reason" in e and (e["reason"]!="ok" or e["zram_kib"] or e["max_vram_kib"]>225280
                or e["min_available_kib"]<32768 or not 1000<=e["cell_mC"]<70000
                or not 1000<=e["rsx_mC"]<70000):
            raise ValueError("device guard")
    rows=events[1:-2:2]
    for i,r in enumerate(rows):
        done=events[2*i+2]
        if (r["round"]!=i//4 or r["mode"]!=(i%4+i//4)%4
                or r["before"]!=0 or r["after"]!=PAGES or r["verified"]!=SIZE
                or r["swapin"]!=PAGES or r["swapout"] or r["read"]!=SIZE
                or not 0<r["seconds"]<30 or not 0<r["pageout"]<30
                or any(type(r[k]) is not int or r[k]<0 for k in ("hits","misses"))
                or r["hits"]+r["misses"]!=PAGES or r["misses"]<SIZE//CACHE-7
                or done["event"]!="account" or done["steps"]!=i+1
                or done["task_read"]!=(i+1)*SIZE or done["pswpin"]!=(i+1)*PAGES):
            raise ValueError("coverage, values, schedule or cache")
    modes={}
    for i,name in enumerate(MODES):
        units=[r for r in rows if r["mode"]==i]
        modes[name]=dict(seconds=distribution(r["seconds"] for r in units),
                         pageout=distribution(r["pageout"] for r in units),
                         mib_s=distribution(16/r["seconds"] for r in units),
                         misses=distribution(r["misses"] for r in units),
                         fill_mib=distribution(r["misses"]*CACHE/(1<<20) for r in units),
                         hit_fraction=distribution(r["hits"]/PAGES for r in units))
    def ratio(a,b,key):
        groups=[{r["mode"]:r[key] for r in rows[i:i+4]} for i in range(0,20,4)]
        return distribution(g[a]/g[b] for g in groups)
    outer=data["outer_sectors"]
    if len(outer)!=2 or any(len(x)!=2 or any(type(i) is not int or i<0 for i in x) for x in outer):
        raise ValueError("outer sample")
    read,write=((b-a)*512 for a,b in zip(*outer))
    if read<released["read"] or write<released["write"]:
        raise ValueError("outer sample excludes inside")
    return dict(modes=modes,outer_read=read,outer_write=write,checked_bytes=20*SIZE,
                striped_vs_linear=ratio(3,2,"seconds"),fills_ratio=ratio(3,2,"misses"),
                populate_gain=ratio(0,1,"seconds"))


if __name__=="__main__":
    files={n:(OUT/n).read_bytes() for n in probe.OUTPUT}
    data=dict(binary=probe.verify(files,probe.sources()),compiler=files["compiler.txt"].decode().splitlines(),
              cache_bytes=CACHE,events=audit.read(OUT/"events.json"),
              outer_sectors=outer_pair(OUT/"outer.start",OUT/"outer.end"))
    data["summary"]=analyze(data)
    (OUT/"summary.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    for mode,r in data["summary"]["modes"].items():
        print(mode,r["mib_s"],r["misses"]["median"])
