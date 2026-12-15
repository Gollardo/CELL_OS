"""Match existing, owner-supplied PS3 output triplets to dated historical runs."""
import hashlib
from pathlib import Path
import sys

from report import HISTORY, read, compare, check_metrics, store_report

folder=Path(sys.argv[1])
reference=Path(sys.argv[2])
dest=Path(sys.argv[3])
dest.mkdir(parents=True,exist_ok=True)
original={f.read_bytes():f.stem for f in HISTORY.glob("*.json")}
series={}
sources={}
for f in sorted(folder.glob("*/ppe.json")):
    compare(reference,f.with_suffix(""))
    metrics=read(f)
    check_metrics(metrics)
    data=f.read_bytes()
    name=original.get(data,"unattributed")
    if name in sources:
        raise ValueError("duplicate or ambiguous input")
    sources[name]={ext:hashlib.sha256(f.with_suffix("."+ext).read_bytes()).hexdigest()
                   for ext in ("json","txt","logits")}
    label="run1–3" if name in ("run1","run2","run3") else name
    series.setdefault("PS3/archive/"+label,[]).append(metrics)
if not set(original.values()).issubset(sources):
    raise ValueError("missing historical data")
store_report(dest,{"type":"existing PS3 outputs only","hashes":sources},series)
