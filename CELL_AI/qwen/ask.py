"""Tokenize and decode locally. The PS3 computes the complete greedy path."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tarfile
import time

ROOT=Path(__file__).resolve().parents[1]
MODEL=ROOT/"build/qwen-coder"
TOKENIZER="c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539"
BACKENDS=("scalar","optimized","spu","expanded")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def encode(tok,task):
    if not task.strip() or "<|" in task:
        raise ValueError("use a non-empty task without special tokens")
    text="<|im_start|>user\n"+task+"<|im_end|>\n<|im_start|>assistant\n"
    ids=tok.encode(text,add_special_tokens=False).ids
    if len(ids)>64:
        raise ValueError(f"{len(ids)} prompt tokens including the template, limit is 64")
    return ids


def package(backend,ids):
    if backend not in BACKENDS:
        raise ValueError("unsupported backend")
    folder=ROOT/"build/qwen-expand" if backend=="expanded" else MODEL
    manifest=(folder/"manifest.sha256").read_text().splitlines()
    expected={f:v for v,f in (s.split() for s in manifest)}
    payload=(folder/backend).read_bytes()
    if sha(payload)!=expected[backend]:
        raise ValueError("changed executable")
    files={backend:payload,"input.ids":(" ".join(map(str,ids))+"\n").encode()}
    files["manifest.sha256"]="".join(f"{sha(v)}  {k}\n" for k,v in files.items()).encode()
    archive=io.BytesIO()
    with tarfile.open(fileobj=archive,mode="w",format=tarfile.USTAR_FORMAT) as tar:
        for name,val in files.items():
            entry=tarfile.TarInfo(name)
            entry.mode=0o700 if name==backend else 0o600
            entry.size=len(val)
            tar.addfile(entry,io.BytesIO(val))
    return archive.getvalue()


def ask(tok,task,host,dirname,backend,limit):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]*",host) or not re.fullmatch(r"\.qwen\.[a-zA-Z0-9]{8}",dirname):
        raise ValueError("invalid destination")
    if not 1<=limit<=32:
        raise ValueError("limit should be 1..32")
    ids=encode(tok,task)
    archive=package(backend,ids)
    script=(ROOT/"qwen/device.sh").read_text()
    command=shlex.join(["bash","-c",script,"ask",dirname,"1",str(limit),"ask-"+backend])
    cmd=["ssh","-o","StrictHostKeyChecking=yes","-o","BatchMode=yes","-o","ConnectTimeout=12",
         "-o","ServerAliveInterval=30","cell@"+host,command]
    print(f"PS3 · {backend} · {len(ids)} входных токенов",file=sys.stderr,flush=True)
    start=time.monotonic()
    generated=[]
    shown=""
    elapsed=0.
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        proc.stdin.write(archive)
        proc.stdin.close()
        for line in proc.stdout:
            r=json.loads(line)
            if (r["step"]!=len(generated) or r["prompt"]!=len(ids) or
                    not 0<=r["id"]<151936 or len(generated)>=limit):
                raise ValueError("bad response")
            elapsed+=r["seconds"]+(r["setup"] if not generated else 0)
            generated.append(r["id"])
            # Wait for complete UTF-8 bytes before printing a token fragment.
            decoded=tok.decode(generated)
            if decoded.endswith("\ufffd"):
                continue
            safe="".join(c for c in decoded if c.isprintable() or c in "\n\t")
            if safe.startswith(shown):
                print(safe[len(shown):],end="",flush=True)
                shown=safe
        status=proc.wait()
    print(flush=True)
    if status or not generated or (len(generated)<limit and generated[-1] not in (151643,151645)):
        raise RuntimeError(f"incomplete PS3 run (status {status})")
    reason="EOS" if generated[-1] in (151643,151645) else "лимит"
    print(f"{reason} · ID {generated} · расчёт {elapsed:.2f} с · с проверкой файла и SSH "
          f"{time.monotonic()-start:.2f} с",file=sys.stderr)
    return generated


def main():
    from tokenizers import Tokenizer
    parser=argparse.ArgumentParser()
    parser.add_argument("task",help="one code question")
    parser.add_argument("--backend",choices=BACKENDS,default="expanded")
    parser.add_argument("--limit",type=int,choices=range(1,33),default=8)
    parser.add_argument("--directory",default=os.getenv("CELL_QWEN_DIR"),required="CELL_QWEN_DIR" not in os.environ)
    args=parser.parse_args()
    vocab=(MODEL/"tokenizer.json").read_bytes()
    if sha(vocab)!=TOKENIZER:
        raise ValueError("different tokenizer")
    ask(Tokenizer.from_str(vocab.decode()),args.task,os.environ["CELL_PS3_HOST"],
        args.directory,args.backend,args.limit)


if __name__=="__main__":
    main()
