"""Import the installed script's results in run order without host paths."""
from pathlib import Path
import hashlib
import re
import sys
from report import compare, read, check_metrics, store_report

folder,ref,dest=map(Path,sys.argv[1:])
rows=[]
checks=[]
for d in sorted(folder.glob("run.*"),key=lambda p:int((p/"ordinal").read_text())):
    if int((d/"ordinal").read_text())!=len(rows)+1:
        raise ValueError("missing or duplicate run")
    compare(ref,d/"ppe")
    row=read(d/"ppe.json")
    check_metrics(row)
    text=(d/"official.log").read_text()
    if "Linux 6.18.67-cell-ai-wifi ppc64" not in text:
        raise ValueError("different kernel")
    hashes={}
    for ext in ("json","txt","logits"):
        name="ppe."+ext
        h=hashlib.sha256((d/name).read_bytes()).hexdigest()
        if h+"  "+name not in text:
            raise ValueError("transfer hash "+name)
        hashes[ext]=h
    checks.append(hashes)
    for k in ("pswpin","pswpout","oom_kill"):
        a,b=map(int,re.findall("^"+k+r"\s+(\d+)$",text,re.M))
        row["delta_"+k]=b-a
    if row["delta_oom_kill"]:
        raise ValueError("OOM")
    rows.append(row)
if len(rows)!=5:
    raise ValueError("expected five results")
dest.mkdir(parents=True,exist_ok=True)
store_report(dest,dict(id="A00-02",date="2026-12-14",kernel="6.18.67-cell-ai-wifi",
                       baseline="76328ca29157121d0f312a31c84fab68257f3df1",
                       cache="sha256sum before each run, residency not probed",hashes=checks),
             {"PS3/ref/official":rows})
