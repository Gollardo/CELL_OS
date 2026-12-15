"""Pairs of C expressions. The answer key is used by the scorer only."""
from pathlib import Path
import json

HERE=Path(__file__).parent
OUT=HERE.parents[1]/"build/q902"
GROUPS=("order","bitwise","arithmetic","shift","parity","comparison")
# For each family, expression 0 maps to word 0, expression 1 to word 1.
PAIRS=(
    ("x>y?x:y","x<y?x:y","max","min"),
    ("x&y","x|y","AND","OR"),
    ("x+y","x-y","add","sub"),
    ("x<<1","x>>1","left","right"),
    ("(x&1)==0","(x&1)!=0","even","odd"),
    ("x==y","x!=y","equal","different"),
)
MODES=("letters","names","short")
INTRO=("Classify the C function below. Both arguments are unsigned integers. "
       "Pick the correct label. Answer with only ")


def prompt(mode,expr,a,b):
    if mode=="letters":
        return INTRO+f"A or B.\nreturn {expr};\nA: {a}\nB: {b}"
    if mode=="names":
        return INTRO+f"{a} or {b}.\nreturn {expr};"
    if mode=="short":
        return f"C: unsigned x,y; return {expr};\nAnswer {a} or {b} only."
    raise ValueError("unknown template")


def records(mode):
    rows=[]
    for category,(x,y,one,two) in zip(GROUPS,PAIRS):
        for expr,correct in ((x,one),(y,two)):
            for a,b in ((one,two),(two,one)):
                labels=["A","B"] if mode=="letters" else [a,b]
                rows.append(dict(task=prompt(mode,expr,a,b),limit=1,category=category,
                                 expr=expr,words=[a,b],labels=labels,correct=correct,
                                 expected=labels[int(b==correct)]))
    return rows


def sessions():
    return [mode+str(i) for i in range(2) for mode in MODES]


def indices(session):
    if session not in sessions():
        raise ValueError("unknown session")
    # Keep both orientations of one function in the same batch.
    offset=3*int(session[-1])
    return [[4*(offset+i)+j,4*(offset+i)+j+1] for i in range(3) for j in (0,2)]


def requests(session):
    source=records(session[:-1])
    return [[dict(task=source[i]["task"],limit=1) for i in group] for group in indices(session)]


def write_lines(path,records):
    path.write_text("".join(json.dumps(r)+"\n" for r in records))


if __name__=="__main__":
    import argparse
    from window_reference import generate
    from tokenizers import Tokenizer
    import ask
    import hashlib
    parser=argparse.ArgumentParser()
    parser.add_argument("--reference",action="store_true")
    args=parser.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    raw=(ask.MODEL/"tokenizer.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=ask.TOKENIZER:
        raise ValueError("unexpected tokenizer")
    tok=Tokenizer.from_str(raw.decode())
    for name in sessions():
        limits=[]
        for group in requests(name):
            length=sum(len(ask.encode(tok,t["task"])) for t in group)
            if length>128:
                raise ValueError("batch too long")
            limits.append(length)
        print(name,limits,flush=True)
        write_lines(OUT/f"{name}.input.jsonl",requests(name))
    for mode in MODES:
        folder=OUT/mode
        folder.mkdir(exist_ok=True)
        for t in records(mode):
            for word in t["labels"]:
                if len(tok.encode(word,add_special_tokens=False).ids)!=1:
                    raise ValueError("label does not fit one token")
        write_lines(folder/"tasks.jsonl",records(mode))
        if args.reference:
            generate(folder/"tasks.jsonl",folder)
