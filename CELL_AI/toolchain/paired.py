"""Interleaved x86_64 diagnostic, run in the completed CELL build directory."""
from pathlib import Path
import hashlib
import json
import platform
import subprocess
import sys
import tempfile

if platform.machine() != "x86_64":
    raise SystemExit("builder only")
reference=json.loads(Path("out/reference.json").read_text())
bins=["build/native-ref","build/native-rows4"]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(binary, dst):
    p=subprocess.run([binary,"build/stories15M.bin","build/llama2.c/tokenizer.bin",dst],
                     check=True, capture_output=True, timeout=90)
    got=json.loads(p.stderr)
    for k in ("seed","ids","generated","nonfinite","temperature","prompt","prompt_tokens"):
        if got[k]!=reference[k]:
            raise ValueError(k)
    if p.stdout!=Path("out/reference.txt").read_bytes() or digest(dst)!=digest("out/reference.logits"):
        raise ValueError("text or logits")
    return got


with tempfile.TemporaryDirectory(dir="build") as d:
    dst=Path(d)/"first"
    data={"kernel":platform.release(),"executables":{p:digest(p) for p in bins},"rounds":[]}
    for b in bins:
        run(b,dst)
    for i in range(6):
        order=bins[::-1] if i%2 else bins
        data["rounds"].append({b.split("-")[-1]:run(b,dst) for b in order})
        print("pair",i+1,"OK",file=sys.stderr)
    print(json.dumps(data))
