"""Screen 4-bit grouping on the host without touching PS3 storage."""
from accuracy import ref,BUILD,Tokenizer,TASKS,np,os,json
import accuracy
from pathlib import Path


def transform(w,bits):
    if w.ndim!=2:
        return w
    g=w.reshape(-1,32 if bits=="sym32" else 64)
    def rounded(a):
        m,e=np.frexp(a)
        return np.ldexp(np.rint(m*256)/256,e)
    if bits=="aff64":
        low=rounded(g.min(1))
        s=rounded((g.max(1)-low)/15)
        low=low[:,None]
        s=np.where(s>0,s,1)[:,None]
        return (np.clip(np.rint((g-low)/s),0,15)*s+low).reshape(w.shape)
    if bits=="neg64":
        peak=g[np.arange(len(g)),np.abs(g).argmax(1)]
        s=rounded(-peak/8)
        s=np.where(s!=0,s,1)[:,None]
        return (np.clip(np.rint(g/s),-8,7)*s).reshape(w.shape)
    s=rounded(np.abs(g).max(1)/7)
    s=np.where(s>0,s,1)[:,None]
    return (np.clip(np.rint(g/s),-7,7)*s).reshape(w.shape)


def main():
    os.chdir(BUILD.parent/"qwen-coder")
    shapes,offsets=ref.layout()
    tok=Tokenizer.from_file("tokenizer.json")
    base=np.fromfile(BUILD/"ref16/fixed.logits",dtype=">f4").reshape(-1,151936)
    data=[]
    accuracy.transform=transform
    for bits in ("sym32","aff64","neg64"):
        r=accuracy.run(bits,shapes,offsets,tok)
        rows=[t for q in r["tasks"] for t in q["trace"]]
        v=np.fromfile(BUILD/f"ref{bits}/fixed.logits",dtype=">f4").reshape(len(rows),-1)
        r["ppl"]=float(np.exp(np.mean([t["nll"] for t in rows])))
        r["hits"]=sum(t["target"]==t["pick"] for t in rows)
        r["same_top"]=int(np.sum(v.argmax(1)==base.argmax(1)))
        r["rel_l2"]=float(np.linalg.norm(v-base)/np.linalg.norm(base))
        print(bits,r["hits"],len(rows),r["ppl"],r["same_top"],r["rel_l2"],flush=True)
        data.append(r)
        (BUILD/"screen.json").write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")


if __name__=="__main__":
    main()
