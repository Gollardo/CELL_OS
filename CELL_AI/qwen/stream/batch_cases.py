"""Generate bounded PS3 experiments and the corresponding serial references."""
from pathlib import Path
import json

HERE=Path(__file__).parent
OUT=HERE.parents[1]/"build/q715"
LENGTHS={"live":[18,24,22,18],"sweep":[18,25,32,47,64],"decode":[18]*5}
ORDER=((1,2,3,4),(2,4,1,3),(3,1,4,2),(4,3,2,1),(2,3,4,1))


def groups(name):
    mixed=[("live",i,n) for i,n in enumerate((5,3,2,2))]
    if name=="pilot":
        # Exit the middle and first lanes via EOS before their limits.
        return [[("live",i,n) for i,n in ((2,4),(0,6),(3,4),(1,3))]]
    if name=="boundary":
        return [[("sweep",4,1)]*2,[("sweep",2,1)]*4,
                [("sweep",i,1) for i in range(4)]]
    if name in [f"width{i}" for i in range(5)]:
        return [[("decode",0,2)]*lanes for lanes in ORDER[int(name[-1])]]
    if name in [f"pair{i}" for i in range(5)]:
        serial=[[task] for task in mixed]
        return serial+[mixed] if int(name[-1])%2==0 else [mixed]+serial
    raise ValueError("unknown experiment")


def cases():
    return ["pilot","boundary"]+[f"{s}{i}" for i in range(5) for s in ("width","pair")]


def requests(name):
    src={}
    for key,file in zip(("live","sweep","decode"),("window_tasks","prefill_tasks","quad_decode")):
        src[key]=[json.loads(s) for s in (HERE/(file+".jsonl")).read_text().splitlines()]
    return [[dict(task=src[series][task]["task"],limit=limit)
             for series,task,limit in group] for group in groups(name)]


def budget(name):
    return sum(limit for group in groups(name) for _,_,limit in group)


if __name__=="__main__":
    OUT.mkdir(exist_ok=True,parents=True)
    for name in cases():
        assert budget(name)<=24
        text="".join(json.dumps(batch)+"\n" for batch in requests(name))
        (OUT/f"{name}.input.jsonl").write_text(text)
        print(name,budget(name))
