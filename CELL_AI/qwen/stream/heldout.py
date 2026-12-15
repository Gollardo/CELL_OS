"""Cross-check the live sequence independently, then score four held-out prompts."""
import json
import os
from pathlib import Path
import numpy as np
from tokenizers import Tokenizer
from stage import BUILD
import accuracy
import screen
from accuracy import ref


def main():
    os.chdir(BUILD.parent/"qwen-coder")
    folder=BUILD.parent/"qresident"
    tok=Tokenizer.from_file("tokenizer.json")
    shapes,offs=ref.layout()
    tasks=[json.loads(line) for line in Path(__file__).with_name("examples.jsonl").read_text().splitlines()]
    result={}
    for bits in ("neg64",16,8):
        def weight(k,start=0,stop=None):
            a=np.memmap(ref.WEIGHT,mode="r",offset=offs[k],shape=tuple(shapes[k]),dtype="<u2")
            x=(a[start:stop].astype(np.uint32)<<16).view(np.float32)
            return screen.transform(x,bits) if bits=="neg64" else accuracy.transform(x,bits)
        rows=[]
        with (folder/f"{bits}.logits").open("wb") as file,(folder/f"{bits}.hidden").open("wb") as states:
            for task,answer in zip(tasks,["1024","4","4","4","3","5"]):
                prompt="<|im_start|>user\n"+task["task"]+"<|im_end|>\n<|im_start|>assistant\n"
                ids=tok.encode(prompt,add_special_tokens=False).ids
                out=[]
                for _ in range(task["limit"]):
                    v,h=ref.evaluate(ids+out,shapes,offs,weight)
                    v.astype(">f4").tofile(file)
                    h.astype(">f4").tofile(states)
                    out.append(int(np.argmax(v)))
                    if out[-1] in (151645,151643):
                        break
                rows.append(dict(task=task["task"],ids=out,text=tok.decode(out),expected=answer,
                                 exact=tok.decode(out)==answer,eos=out[-1] in (151645,151643)))
        result[str(bits)]=rows
        print(bits,[x["text"] for x in rows],flush=True)
        (folder/"tasks.json").write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    main()
