"""Compare every generated step against the independent full-context calculation."""
from pathlib import Path
import math
import hashlib
import json
import struct
import sys

# Fixed before testing PS3. Require the exact greedy path as well.
ABS_LIMIT=0.01
REL_LIMIT=0.001


def digest(path):
    with open(path,"rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def compare(ref,actual,width,rows,winners=None):
    line=struct.Struct(f">{width}f")
    if any(p.stat().st_size!=line.size*rows for p in (ref,actual)):
        raise ValueError("unexpected vector length")
    largest=relative=total=0.
    with ref.open("rb") as a,actual.open("rb") as b:
        for i in range(rows):
            x,y=line.unpack(a.read(line.size)),line.unpack(b.read(line.size))
            if not (all(map(math.isfinite,x)) and all(map(math.isfinite,y))):
                raise ValueError("nonfinite values")
            if winners is not None and any(max(range(width),key=z.__getitem__)!=winners[i] for z in (x,y)):
                raise ValueError("greedy mismatch")
            err=[abs(v-w) for v,w in zip(x,y)]
            largest=max(largest,max(err))
            total+=sum(err)
            relative=max(relative,math.sqrt(sum(v*v for v in err)/max(sum(v*v for v in x),1e-30)))
    if (winners is not None and largest>ABS_LIMIT) or relative>REL_LIMIT:
        raise ValueError(f"{actual}: abs={largest}, relative={relative}")
    return dict(count=rows*width,max_abs=largest,mean_abs=total/(rows*width),
                max_relative_l2=relative,sha256=digest(actual),reference_sha256=digest(ref))


def check(root,folder,stem,log):
    reference=json.loads((root/"reference.json").read_text())
    steps=[json.loads(line) for line in (folder/log).read_text().splitlines()]
    tokens=reference["output"]
    if [r["id"] for r in steps]!=tokens:
        raise ValueError("different output")
    for i,r in enumerate(steps):
        if r["step"]!=i or r["prompt"]!=len(reference["input"]):
            raise ValueError("unexpected position")
        want=988097824-32288+(r["prompt"] if i==0 else 1)*1792
        if r["bytes"]!=want or r["seconds"]<=0:
            raise ValueError(f"incomplete step: {r['bytes']} != {want}")
        if (any(not math.isfinite(v) or v<0 for v in r.values())
                or sum(r[k] for k in ("body","head","io","unpack"))>r["seconds"]
                or r["head_io"]>r["io"] or r["head_unpack"]>r["unpack"]):
            raise ValueError("invalid timers")
    return dict(steps=steps,
                logits=compare(root/"numpy.logits",folder/(stem+".logits"),151936,len(tokens),tokens),
                hidden=compare(root/"numpy.hidden",folder/(stem+".hidden"),896,len(tokens)*24))


if __name__=="__main__":
    root=Path(sys.argv[1])
    result=check(root,root,"steps","x86.jsonl")
    print(result["logits"],result["hidden"])
