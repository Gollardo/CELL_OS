"""Pair the two PS3 heads on fixed prompts with known dense reference vectors."""
import hashlib
import json
from pathlib import Path
import fim
import fim_cases as fills
import rank

OUT=Path(__file__).resolve().parents[2]/"build/q717"
SERIES=("pilot","single0","single1","name","operator","plain")
CHAT="print(2**10)\nOutput only."
DIGITS=list("0123456789")
BUDGET=dict(pilot=10,single0=10,single1=10,name=24,operator=24,plain=5)
MODES={s:("selected" if s=="plain" else "reverse" if s in ("single1","operator") else "paired")
       for s in SERIES}


def tokenizer():
    import agent
    from tokenizers import Tokenizer
    raw=(agent.ask.MODEL/"tokenizer.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=agent.ask.TOKENIZER:
        raise ValueError("unexpected tokenizer")
    return Tokenizer.from_str(raw.decode())


def spread(tok):
    """Four IDs per embedding chunk. Include the short last chunk in reverse."""
    lanes=[[] for _ in range(4)]
    for start in range(0,151643,4800):
        ids=range(start,min(start+4800,151643))
        if start+4800>151643:
            ids=reversed(ids)
        found=[]
        for i in ids:
            word=tok.decode([i])
            if (word.strip() and "<|" not in word and
                    tok.encode(word,add_special_tokens=False).ids==[i]):
                found.append(word)
                if len(found)==4:
                    break
        if len(found)!=4:
            raise ValueError("coverage")
        for a,w in zip(lanes,found):
            a.append(w)
    return lanes


def groups(name,tok):
    if name not in SERIES:
        raise ValueError("unknown ranking probe")
    def chat(c):
        return dict(task=CHAT,choices=c)
    if name=="plain":
        return [[chat(DIGITS),chat(DIGITS[::-1])],
                [chat(list("10")),chat(DIGITS),chat(list("0123"))]]
    if name=="pilot":
        src=[[chat(DIGITS)],[chat(c) for c in spread(tok)]]
    elif name in fills.MODES:
        rows=fills.records(name)
        src=[[dict(fills.request(r),choices=r["labels"]) for r in rows[i:i+4]]
             for i in range(0,12,4)]
    else:
        src=[[chat(DIGITS)]]*5
    def reverse(group):
        return [dict(r,choices=r["choices"][::-1]) for r in group]
    return [g for i,group in enumerate(src) for g in
            ((reverse(group),group) if i%2 else (group,reverse(group)))]


def encode(name,tok,group):
    import agent
    encoder=(lambda q:fim.encode(tok,q)) if name in fills.MODES else None
    return rank.parse(json.dumps(group),tok,lambda s:agent.ask.encode(tok,s),len(group),encoder)


def details(name,tok):
    result=[]
    for i,group in enumerate(groups(name,tok)):
        block=[]
        for j,((ids,options),q) in enumerate(zip(encode(name,tok,group),group)):
            index=4*(i//2)+j if name in fills.MODES else 0
            block.append(dict(index=index,prompt=len(ids),labels=q["choices"],candidate_ids=options))
        result.append(block)
    if sum(map(len,result))!=BUDGET[name]:
        raise ValueError("wrong coverage")
    return result


def prepare():
    OUT.mkdir(exist_ok=True,parents=True)
    tok=tokenizer()
    for name in SERIES:
        plan=details(name,tok)
        print(name,MODES[name],BUDGET[name],[(sum(x["prompt"] for x in g),
              len({i for r in g for i in r["candidate_ids"]})) for g in plan])
        with (OUT/f"{name}.input.jsonl").open("w") as f:
            for g in groups(name,tok):
                print(json.dumps(g,ensure_ascii=False),file=f)


if __name__=="__main__":
    prepare()
