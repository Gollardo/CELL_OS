"""32 data bytes + one signed BF16 scale per 64 values."""
from pathlib import Path
import hashlib
import json
import numpy as np
from stage import BUILD


def encode(a):
    rows=a.reshape(-1,64)
    peak=rows[np.arange(len(rows)),np.argmax(np.abs(rows),axis=1)]
    scale=-peak/8
    scale[scale==0]=1
    bits=scale.view(np.uint32)
    b=(bits+0x7fff+((bits>>16)&1))>>16
    s=(b<<16).view(np.float32)
    q=np.clip(np.rint(rows/s[:,None]),-8,7)
    err=q*s[:,None]-rows
    u=(q+8).astype(np.uint8)
    packed=u[:,:32]|(u[:,32:]<<4)
    return (packed.tobytes()+b.astype(">u2").tobytes(),
            float(np.sum(err*err,dtype=np.float64)),float(np.sum(rows*rows,dtype=np.float64)))


def main():
    folder=BUILD.parent/"qresident"
    folder.mkdir(exist_ok=True)
    pack=json.loads((BUILD/"pack.json").read_text())
    w=BUILD.parent/"qwen-coder/model.safetensors"
    with w.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=pack["source"]:
            raise ValueError("unexpected source")
    data=np.memmap(w,mode="r",dtype="<u2")
    digest=hashlib.sha256()
    num=den=0.
    path=folder/"signed.weights"
    with path.open("wb") as file:
        for off,n,matrix in pack["pieces"]:
            raw=data[off//2:off//2+n]
            if matrix:
                blob,e,d=encode((raw.astype(np.uint32)<<16).view(np.float32))
                num+=e
                den+=d
            else:
                blob=raw.tobytes()
            file.write(blob)
            digest.update(blob)
    if path.stat().st_size!=pack["modes"]["seq4"]["bytes"]:
        raise ValueError("wrong size")
    info=dict(format="signed64",source=pack["source"],bytes=path.stat().st_size,
              sha256=digest.hexdigest(),weight_rel_l2=(num/den)**.5)
    print(info)
    (folder/"signed.json").write_text(json.dumps(info,indent=2)+"\n")


if __name__=="__main__":
    main()
