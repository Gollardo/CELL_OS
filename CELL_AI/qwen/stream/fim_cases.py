"""Twelve pairs of missing names and operators in the same unsigned C functions."""
from pathlib import Path
import json
import choices_cases as baseline
import fim

OUT=Path(__file__).resolve().parents[2]/"build/q903"
MODES=("name","operator")
# left and right are expressions on either side of the missing operator.
TEMPLATES=(
    ("x",">","<","y ? x : y"),
    ("x","&","|","y"),
    ("x","+","-","y"),
    ("x","<<",">>","1"),
    ("(x & 1)","==","!=","0"),
    ("x","==","!=","y"),
)


def records(mode):
    if mode not in MODES:
        raise ValueError("unknown insertion task")
    rows=[]
    for category,pair,frame in zip(baseline.GROUPS,baseline.PAIRS,TEMPLATES):
        left,one,two,right=frame
        for k,op in enumerate((one,two)):
            word=pair[2+k]
            expr=f"{left} {op} {right}"
            if expr.replace(" ","")!=pair[k]:
                raise ValueError("expression differs from control")
            signature=f"unsigned {word}(unsigned x, unsigned y) {{ return "
            code=signature+expr+"; }"
            if mode=="name":
                before="unsigned"
                options=list(pair[2:])
            else:
                before=signature+left
                options=[one,two]
            expected=" "+options[k]
            if not code.startswith(before+expected):
                raise ValueError("wrong insertion offset")
            after=code[len(before+expected):]
            rows.append(dict(before=before,after=after,limit=1,category=category,
                             code=code,labels=[" "+s for s in options],expected=expected))
    return rows


def request(row):
    return {k:row[k] for k in ("before","after","limit")}


def groups(mode):
    rows=records(mode)
    return [[request(t) for t in rows[start:start+4]] for start in range(0,12,4)]


def tokens(tok,row):
    choice=[]
    for s in row["labels"]:
        ids=tok.encode(s,add_special_tokens=False).ids
        if len(ids)!=1 or tok.decode(ids)!=s:
            raise ValueError("target must be one token including the space")
        choice.extend(ids)
    return choice


def prepare(reference=False):
    from window_reference import generate,ask
    from tokenizers import Tokenizer
    import hashlib
    raw=(ask.MODEL/"tokenizer.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=ask.TOKENIZER:
        raise ValueError("changed tokenizer")
    tok=Tokenizer.from_str(raw.decode())
    for mode in MODES:
        folder=OUT/mode
        folder.mkdir(exist_ok=True,parents=True)
        for t in records(mode):
            tokens(tok,t)
            q=request(t)
            raw="<|fim_prefix|>"+t["before"]+"<|fim_suffix|>"+t["after"]+"<|fim_middle|>"
            if fim.encode(tok,q)!=tok.encode(raw,add_special_tokens=False).ids:
                raise ValueError("mismatch with text encoding")
        lengths=[[len(fim.encode(tok,q)) for q in group] for group in groups(mode)]
        if any(sum(a)>128 for a in lengths):
            raise ValueError("batch too long")
        print(mode,lengths,flush=True)
        baseline.write_lines(OUT/f"{mode}.input.jsonl",groups(mode))
        baseline.write_lines(folder/"tasks.jsonl",[q for group in groups(mode) for q in group])
        if reference:
            generate(folder/"tasks.jsonl",folder,request_encoder=fim.encode)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--reference",action="store_true")
    prepare(parser.parse_args().reference)
