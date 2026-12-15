"""Audit signed64 DMA geometry and SPU byte masks before launching a test."""
import argparse
import hashlib
import struct
import quad_test
from stage import BUILD

OUT=BUILD.parent/"q708"
DIGEST="d7a2e47493a652c314592cd3f44ab39091b096c1e506ad3464ab8fadf25e2da4"
SHAPES=quad_test.SHAPES+((896,4800),(896,3136))


def plan(n,d):
    if (n,d) not in SHAPES:
        raise ValueError("unsupported packed shape")
    codes=n*2
    scales=n//8
    groups=n//16
    if groups%8 or scales!=2*groups or codes!=32*groups:
        raise ValueError("group alignment")
    for addr in (81920,163840):
        if not (addr+68096+codes<=addr+77824 and addr+77824+scales<=addr+81920
                and addr+81920<=245760 and 4096+16*n<=81920):
            raise ValueError("packed DMA collision")
    # Two 16-byte code loads per group, before any store to that group.
    for j in range(groups):
        if (j+1)*256>68096+(j+1)*32 or (j+1)*256>77824:
            raise ValueError("in-place unpack clobbers later input")
    count=0
    for worker in range(6):
        lo,hi=(d//4*worker//6,d//4*(worker+1)//6)
        word=((1 if n==896 else 2)<<24)|(lo<<8)|(hi-lo)
        if not (0<=lo<hi and hi-lo<=255 and (word&255)==hi-lo and ((word<<8)&0xffffffff)>>16==lo):
            raise ValueError("bad command")
        for t in range(lo,hi):
            if t!=count or 64*(t+1)>16*d:
                raise ValueError("row coverage")
            for base,size,end in ((0,codes,d*n//2),(d*n//2,scales,d*n//64*34)):
                if not (0<size<=16384 and size%16==0 and base%128==0 and base+(t+1)*size<=end):
                    raise ValueError("packed plane overflow")
            count+=1
    if 4*count!=d:
        raise ValueError("missing tile")
    return d


def check_program(code):
    if len(code)!=2000 or hashlib.sha256(code).hexdigest()!=DIGEST:
        raise ValueError("SPU signed64 image mismatch")
    # Read the assembled .byte tables. Cover every nibble in every lane.
    base=bytes.fromhex("4b000000")*4
    def shuffle(a,b,address):
        raw=a+b
        return bytes(raw[i] for i in code[address:address+16])
    for s in (b"\x3f\x80",b"\x80\x01",b"\xbc\x98"):
        if shuffle(s+bytes(14),bytes(16),0x1f0)!=(s+bytes(2))*4:
            raise ValueError("signed BF16 broadcast")
    for start in range(16):
        lanes=bytes((start+k)%16 for k in range(16))
        actual=[]
        for i in range(4):
            actual.extend(x-8388616 for x in struct.unpack(">4f",shuffle(base,lanes,0x200+16*i)))
        if actual!=[x-8 for x in lanes]:
            raise ValueError("unpack masks")
    return [plan(n,d) for n,d in SHAPES]


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",choices=("packed","packed-all"))
    args=p.parse_args()
    print("covered rows",check_program((OUT/"packed.spu").read_bytes()))
    if args.run:
        quad_test.run(OUT/args.run,"packed.spu",check_program)
