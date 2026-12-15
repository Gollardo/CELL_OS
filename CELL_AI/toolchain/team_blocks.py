"""Audit complete benchmark blocks, including every discarded attempt."""
import lab
import report
import spu


def audit_block(block):
    before,after=block["before"],block["after"]
    if before["oom_kill"]!=after["oom_kill"]:
        raise ValueError("OOM")
    for name,r in block["records"].items():
        mode=name.rsplit("-",1)[-1]
        try:
            report.check_cache(r["usage"],mode)
        except ValueError:
            return True
        if mode=="warm" and r["usage"]["major"]:
            return True
    return any(before[k]!=after[k] for k in ("pswpin","pswpout"))


def collect(dest,names,context,data):
    if not context:
        for name,expected in (("ppe",spu.PPE),("spu",spu.OUTPUT)):
            v=(dest/(name+".vector")).read_bytes()
            if lab.sha(v)!=expected.split()[0]:
                raise ValueError("archived vector changed")
            for path in dest.glob("*-*-*/ppe.json"):
                if path.parent.name.split("-")[1].startswith("spu")==(name=="spu"):
                    path.with_suffix(".logits").write_bytes(v)
    # Keep rejected rounds complete. The quality checks of accepted runs
    # (residency, text, IDs, SHA, absence of paging) are repeated downstream.
    data["blocks"]=[]
    retries=sorted(dest.glob("retry-*"))
    for directory in [*retries,dest]:
        for start in sorted(directory.glob("*.start")):
            r=int(start.stem)
            kept=directory==dest
            block=dict(round=r,accepted=kept,before=report.snapshot(start),
                       after=report.snapshot(directory/f"{r}.end"),records={})
            for name in names:
                for cache in (("warm",) if context else ("cold","warm")):
                    key=f"{r}-{name}-{cache}"
                    d=directory/key
                    row=dict(usage=report.read(d/"usage.json"))
                    if not kept:
                        row.update(metrics=report.read(d/"ppe.json"),before=report.snapshot(d/"before"),
                                   after=report.snapshot(d/"after"))
                        if context:
                            row["checks"]=(d/"ppe.logits").read_text().splitlines()
                    block["records"][key]=row
            if audit_block(block)==kept:
                raise ValueError("unexpected block decision")
            data["blocks"].append(block)
    if [r["round"] for r in data["blocks"] if r["accepted"]]!=list(range(1,6)):
        report.write(dest/"rejected.json",dict(data,status="rejected",reason="retry limit"))
        raise ValueError("retry limit")
