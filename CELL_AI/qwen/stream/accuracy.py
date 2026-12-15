"""Evaluate short Python tasks on the workstation, with fixed reference prefixes.
The decoder below starts with the official tensors, never with packed PS3 files.
"""
from pathlib import Path
import json
import os
import sys
import numpy as np
from tokenizers import Tokenizer
from stage import BUILD

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import reference as ref

TASKS=[("2**10","1024"),('len("Cell")',"4"),("2 + 3","5"),("7 % 4","3"),
       ("3 * 3","9"),("6 // 2","3"),("1 << 2","4"),("int(False)","0"),
       ("len([2,4])","2"),("9 - 4","5")]


def transform(w,bits):
    if bits==16 or w.ndim!=2:
        return w
    g=w.reshape(-1,64)
    cap=127 if bits==8 else 7
    a=np.abs(g).max(1)/np.float32(cap)
    a[a==0]=1
    # Round positive scales independently using frexp and nearest-even.
    m,e=np.frexp(a)
    s=np.ldexp(np.rint(m*256)/256,e)[:,None]
    return (np.clip(np.rint(g/s),-cap,cap)*s).reshape(w.shape)


def run(bits,shapes,offsets,tok):
    def weight(k,start=0,stop=None):
        a=np.memmap(ref.WEIGHT,mode="r",offset=offsets[k],shape=tuple(shapes[k]),dtype="<u2")
        return transform((a[start:stop].astype(np.uint32)<<16).view(np.float32),bits)
    def evaluate(ids):
        return ref.evaluate(ids,shapes,offsets,weight)
    folder=BUILD/f"ref{bits}"
    folder.mkdir(exist_ok=True)
    ids=[int(t) for t in (BUILD/"input.ids").read_text().split()]
    out=[]
    with (folder/"numpy.logits").open("wb") as file,(folder/"numpy.hidden").open("wb") as hidden:
        for i in range(5):
            scores,state=evaluate(ids+out)
            scores.astype(">f4").tofile(file)
            state.astype(">f4").tofile(hidden)
            out.append(int(np.argmax(scores)))
            if out[-1] in (151645,151643):
                break
    result=dict(bits=bits,path=out,text=tok.decode(out),tasks=[])
    print(bits,out,repr(result["text"]),flush=True)
    with (folder/"fixed.logits").open("wb") as f:
        for expr,answer in TASKS:
            q="print("+expr+")\nOutput only."
            prompt="<|im_start|>user\n"+q+"<|im_end|>\n<|im_start|>assistant\n"
            tokens=tok.encode(prompt,add_special_tokens=False).ids
            expected=tok.encode(answer,add_special_tokens=False).ids
            trace=[]
            for token in expected:
                v,state=evaluate(tokens)
                v.astype(">f4").tofile(f)
                nll=float(np.logaddexp.reduce(v.astype(np.float64))-v[token])
                trace.append(dict(target=token,pick=int(np.argmax(v)),nll=nll))
                tokens.append(token)
            result["tasks"].append(dict(expr=expr,answer=answer,trace=trace))
    return result


def main():
    os.chdir(BUILD.parent/"qwen-coder")
    shapes,offsets=ref.layout()
    tok=Tokenizer.from_file("tokenizer.json")
    data=[]
    for bits in (16,8,4):
        r=run(bits,shapes,offsets,tok)
        rows=[t for q in r["tasks"] for t in q["trace"]]
        v=np.fromfile(BUILD/f"ref{bits}/fixed.logits",dtype=">f4").reshape(len(rows),-1)
        if bits==16:
            base=v
        r["ppl"]=float(np.exp(np.mean([t["nll"] for t in rows])))
        r["hits"]=sum(t["target"]==t["pick"] for t in rows)
        r["positions"]=len(rows)
        r["same_top"]=int(np.sum(v.argmax(1)==base.argmax(1)))
        r["max_abs"]=float(np.max(np.abs(v-base)))
        r["rel_l2"]=float(np.linalg.norm(v-base)/np.linalg.norm(base))
        print(bits,r["hits"],len(rows),r["ppl"],r["same_top"],r["rel_l2"],flush=True)
        data.append(r)
        (BUILD/"quality.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    main()
