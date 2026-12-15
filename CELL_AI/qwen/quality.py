"""Preserve the wrong answer as a reproducible quality check."""
import json
from pathlib import Path
import struct
import check
import audit

root=audit.ROOT/"build/qwen-length"
folder=root/"round-1/results"
ref=json.loads((root/"reference.json").read_text())
task='print(len("Cell"))\nOutput only.'
if (ref["sha256"]!=audit.MODEL or ref["prompt"]!="<|im_start|>user\n"+task+"<|im_end|>\n<|im_start|>assistant\n"
        or ref["input"]!=list(map(int,(root/"input.ids").read_text().split()))):
    raise ValueError("unexpected question")
ground_truth=str(len("Cell"))
result=dict(task=task,expected=ground_truth,correct=ref["text"]==ground_truth,reference=ref,
            revision="65e4292",client="0c26a4a",host=(folder/"host").read_text().splitlines(),
            platform_reference="NumPy 2.2.6, macOS arm64",runs={})


def top(path):
    with path.open("rb") as f:
        scores=struct.unpack(">151936f",f.read(4*151936))
    return [(i,scores[i]) for i in sorted(range(len(scores)),key=scores.__getitem__,reverse=True)[:5]]


result["top"]=top(root/"numpy.logits")
for mode in ("spu","expanded"):
    run=check.check(root,folder,mode,mode+".jsonl")
    run["top"]=top(folder/(mode+".logits"))
    run["binary_sha256"]=check.digest(root/mode)
    run["before"]=audit.snapshot(folder,mode+".before")
    run["after"]=audit.snapshot(folder,mode+".after")
    result["runs"][mode]=run
for key in ("logits","hidden"):
    if result["runs"]["spu"][key]["sha256"]!=result["runs"]["expanded"][key]["sha256"]:
        raise ValueError("different results")
print("Expected",ground_truth,"generated",ref["text"],"correct",result["correct"])
(root/"summary.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
