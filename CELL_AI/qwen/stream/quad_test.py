"""Validate SPU command geometry, then optionally run arithmetic in tmpfs."""
import argparse
import hashlib
import json
import struct
import subprocess
import agent
from stage import ssh,BUILD

OUT=BUILD.parent/"q707"
SHAPES=((896,128),(896,896),(896,4864),(4864,896))
DIGEST="d740fb4558f0568c5afd3c87687436ef406344b3526a0c88592edd9006bacda3"


def plan(n,d):
    if (n,d) not in SHAPES:
        raise ValueError("unapproved shape")
    tiles=d//4
    pieces=[14336] if n==896 else [16384]*4+[12288]
    total=16*n
    if sum(pieces)!=total or any(x>16384 or x%128 for x in pieces):
        raise ValueError("unsafe DMA size")
    # Prove the largest four-vector activation and both weight slots fit.
    offset=81920
    for _ in range(2):
        if not (4096+total<=offset and offset+total<=245760
                and 245760+64<=256*1024 and abs((offset^245760)-offset)>=total):
            raise ValueError("LS overlap")
        offset^=245760
    covered=[]
    for i in range(6):
        first=tiles*i//6
        count=tiles*(i+1)//6-first
        word=((1 if n==896 else 2)<<24)|(first<<8)|count
        # The SPU shifts 32-bit words. Its signed 16-bit multiply precedes
        # scaling the four-row offset; all operands must be positive.
        start=((word<<8)&0xffffffff)>>16
        length=word&255
        if not (word>>24==(1 if n==896 else 2) and start==first and length==count
                and length>0 and start<32768 and 4*n<32768):
            raise ValueError("command overflow")
        for t in range(start,start+length):
            if (t+1)*total>n*d*4 or (t+1)*64>d*16:
                raise ValueError("effective address overflow")
            covered.extend(range(t*4,t*4+4))
    if covered!=list(range(d)):
        raise ValueError("missing output row")
    return len(covered)


def check_program(code):
    if len(code)!=1696 or hashlib.sha256(code).hexdigest()!=DIGEST:
        raise ValueError("unexpected SPU image")
    masks=[code[-64+i:][:16] for i in (0,16,32,48)]
    def take(left,right,mask):
        words=struct.pack(">8I",*left,*right)
        return struct.unpack(">4I",bytes(words[k] for k in mask))
    def add(a,b):
        return tuple(x+y for x,y in zip(a,b))
    # A different basis vector each time makes omission and duplication visible.
    for i in range(16):
        data=[int(j==i) for j in range(16)]
        halves=[add(take(data[p:p+4],data[p+4:p+8],masks[0]),
                    take(data[p:p+4],data[p+4:p+8],masks[1])) for p in (0,8)]
        y=add(take(*halves,masks[2]),take(*halves,masks[3]))
        if y!=tuple(int(j==i//4) for j in range(4)):
            raise ValueError("shuffle masks")
    return [plan(n,d) for n,d in SHAPES]


def check(events):
    shapes=[(896,128,1),(896,128,2),(896,896,3),(896,4864,4),
            (4864,896,5),(896,4864,7),(896,128,64)]
    want=[(n,d,m,exact) for exact in (1,0) for n,d,m in shapes]
    if [(r["n"],r["d"],r["m"],r["exact"]) for r in events[:-2]]!=want:
        raise ValueError("test coverage")
    for r in events[:-2]:
        if (r["event"]!="matrix" or not 0<=r["peak"]<=.01 or not 0<=r["rel"]<=.001
                or (r["exact"] and r["peak"]!=0)
                or not all(0<r[k]<35 for k in ("ppe_s","spu_s"))):
            raise ValueError("arithmetic mismatch")
    end,release=events[-2:]
    if (end["event"]!="end" or end["reason"]!="ok" or release["event"]!="released"
            or end["logical"] or end["min_available_kib"]<32768 or end["zram_kib"]
            or end["max_vram_kib"]>225280 or not 1000<=end["cell_mC"]<70000
            or not 1000<=end["rsx_mC"]<70000 or end["hdd_read"]>=8<<20 or end["hdd_write"]>=8<<20
            or release["read"]<end["hdd_read"] or release["write"]<end["hdd_write"]):
        raise ValueError("device guard")
    return max(r["rel"] for r in events[:-2])


def run(root,program="quad.spu",verify=check_program):
    data=(root/"test_quad").read_bytes()
    code=(root.parent/program).read_bytes()
    verify(code)
    digest=hashlib.sha256(code).hexdigest()
    if code not in data or code not in (root/"stream").read_bytes():
        raise ValueError("checked SPU text missing")
    sha=hashlib.sha256(data).hexdigest()
    if sha+"  test_quad"!=(root/"test_quad.sha256").read_text().strip():
        raise ValueError("unexpected test binary")
    if digest+"  quick_image" not in (root/"stream.compiler").read_text().splitlines():
        raise ValueError("unexpected program hash")
    events=run_tmpfs(data,sha)
    rel=check(events)
    report=dict(binary=sha,program=digest,events=events,max_rel=rel)
    (root/"arithmetic.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("relative error",rel,"peak",max(r["peak"] for r in events[:-2]),events[-2:])


def run_tmpfs(data,sha):
    if hashlib.sha256(data).hexdigest()!=sha:
        raise ValueError("unexpected binary digest")
    # Reuse the standard lock, SHA, tmpfs, traps and kernel checks. No weights.
    before,script=agent.SCRIPT.split("args=()",1)
    after=script[script.index('test "$(find /spu'):].split("if [[ $5",1)[0]
    command=before+"timeout -k 5 40 ./stream\n"+after
    result=subprocess.run(ssh(command,str(len(data)),sha),input=data,capture_output=True,timeout=70)
    if result.returncode:
        raise RuntimeError((result.stdout+result.stderr).decode(errors="replace")[-1200:])
    return [json.loads(line) for line in result.stdout.splitlines()]


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",action="store_true",help="execute the checked synthetic program on PS3")
    args=p.parse_args()
    print("covered rows",check_program((OUT/"quad.spu").read_bytes()))
    if args.run:
        run(OUT/"quad")
