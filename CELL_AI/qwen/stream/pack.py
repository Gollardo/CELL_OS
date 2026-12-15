"""Pack fixed Qwen in forward order. No model code, no dtype guessing."""
from pathlib import Path
import hashlib
import json
import os
import sys
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import reference as ref

MODES=("seq4","orig4","seq8","seq16")
SIZE=64


def quant(a,bits):
    x=(a.astype(np.uint32)<<16).view(np.float32).reshape(-1,SIZE)
    mid=1<<(bits-1)
    scale=np.max(np.abs(x),axis=1)/np.float32(mid-1)
    scale[scale==0]=1
    # Positive scales rounded to nearest even BF16.
    u=scale.view(np.uint32)
    b=((u+0x7fff+((u>>16)&1))>>16)
    sc=(b<<16).view(np.float32)
    if not (np.isfinite(sc).all() and (sc>0).all()):
        raise ValueError("invalid scale")
    q=np.clip(np.rint(x/sc[:,None]),1-mid,mid-1).astype(np.int16)
    err=q*sc[:,None]-x
    data=(q+mid).astype(np.uint8)
    if bits==4:
        data=data[:,:32]|(data[:,32:]<<4)
    return (data.tobytes()+b.astype(">u2").tobytes(),
            float(np.sum(err*err,dtype=np.float64)),float(np.sum(x*x,dtype=np.float64)),
            float(np.max(np.abs(err))))


def main():
    folder=HERE.parents[1]/"build/qstream"
    folder.mkdir(exist_ok=True,parents=True)
    os.chdir(folder.parent/"qwen-coder")
    shapes,offsets=ref.layout()
    ref.make_header(offsets)
    (folder/"model_index.h").write_bytes(Path("model_index.h").read_bytes())
    pieces=[]
    for l in range(24):
        for name in ref.LAYOUT:
            key=f"model.layers.{l}."+name
            pieces.append([offsets[key],int(np.prod(shapes[key])),len(shapes[key])==2])
    pieces.append([offsets["model.norm.weight"],896,False])
    for i in range(0,151936,4800):
        pieces.append([offsets["model.embed_tokens.weight"]+1792*i,896*min(4800,151936-i),True])
    assert len(pieces)==321 and sum(n for _,n,_ in pieces)==494032768
    data=np.memmap(ref.WEIGHT,mode="r",dtype="<u2")
    meta=dict(source=ref.SHA,group=SIZE,pieces=pieces,modes={})
    table=[]
    for mode in MODES:
        bits=int(mode[3:] if mode.startswith("seq") else mode[4:])
        order=range(len(pieces))
        if mode=="orig4":
            order=sorted(order,key=lambda i:pieces[i][0])
        entries=[None]*len(pieces)
        target=folder/(mode+".weights")
        digest=hashlib.sha256()
        num=den=peak=0.
        with target.open("wb") as file:
            for i in order:
                offset,n,matrix=pieces[i]
                a=data[offset//2:offset//2+n]
                if matrix and bits<16:
                    blob,e,d,m=quant(a,bits)
                    num+=e
                    den+=d
                    peak=max(peak,m)
                else:
                    blob=a.tobytes()
                entries[i]=[file.tell(),len(blob)]
                if file.tell()%16 or len(blob)%16:
                    raise ValueError("alignment")
                digest.update(blob)
                file.write(blob)
        table.append(entries)
        meta["modes"][mode]=dict(bits=bits,bytes=target.stat().st_size,sha256=digest.hexdigest(),
                                 weight_rel_l2=(num/den)**.5 if den else 0.,weight_max_abs=peak)
        print(mode,meta["modes"][mode],flush=True)
    lines=["/* Generated from the pinned BF16 tensors. */",
           "enum { PARTS=321, HEAD_START=289, FORMATS=4 };",
           "struct Part { unsigned orig, count, matrix, off[FORMATS], size[FORMATS]; };",
           "static const struct Part layout[PARTS]={"]
    for i,(orig,n,m) in enumerate(pieces):
        cols=[",".join(str(t[i][j]) for t in table) for j in (0,1)]
        lines.append("{%d,%d,%d,{%s},{%s}},"%(orig,n,m,*cols))
    lines+=["};","static const unsigned file_bytes[]={"+",".join(str(v["bytes"]) for v in meta["modes"].values())+"};",
            "static const int widths[]={4,4,8,16};"]
    (folder/"layout.h").write_text("\n".join(lines)+"\n")
    (folder/"pack.json").write_text(json.dumps(meta,indent=2)+"\n")


if __name__=="__main__":
    main()
