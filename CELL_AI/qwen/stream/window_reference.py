"""Generate independent signed INT4 traces from the original BF16 file."""
import json
import os
from pathlib import Path
import numpy as np
from tokenizers import Tokenizer
from stage import BUILD
from accuracy import ref
import screen
import ask

ROOT=BUILD.parent/"q704"
TASKS=Path(__file__).with_name("window_tasks.jsonl")


def generate(tasks=TASKS,root=ROOT,*,request_encoder=None):
    os.chdir(ask.MODEL)
    tok=Tokenizer.from_file("tokenizer.json")
    shapes,offs=ref.layout()
    def weight(k,start=0,stop=None):
        data=np.memmap(ref.WEIGHT,mode="r",offset=offs[k],shape=tuple(shapes[k]),dtype="<u2")
        a=(data[start:stop].astype(np.uint32)<<16).view(np.float32)
        return screen.transform(a,"neg64")
    root.mkdir(exist_ok=True)
    records=[]
    with (root/"tasks.logits").open("wb") as file,(root/"tasks.hidden").open("wb") as states:
        for line in tasks.read_text().splitlines():
            item=json.loads(line)
            ids=ask.encode(tok,item["task"]) if request_encoder is None else request_encoder(tok,item)
            output=[]
            for _ in range(item["limit"]):
                scores,hidden=ref.evaluate(ids+output,shapes,offs,weight)
                scores.astype(">f4").tofile(file)
                hidden.astype(">f4").tofile(states)
                output.append(int(scores.argmax()))
                if output[-1] in (151645,151643):
                    break
            records.append(dict(**item,prompt=len(ids),ids=output,text=tok.decode(output),
                                eos=output[-1] in (151645,151643)))
            print(records[-1],flush=True)
    (root/"tasks.json").write_text(json.dumps(records,indent=2)+"\n")


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--prefill",action="store_true",help="Q07-06 length sweep")
    args=parser.parse_args()
    if args.prefill:
        generate(TASKS.with_name("prefill_tasks.jsonl"),BUILD.parent/"q706")
    else:
        generate()
