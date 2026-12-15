"""Fixed C classification workload. Both label orders appear for each expression."""
from pathlib import Path
import json

HERE=Path(__file__).parent
OUT=HERE.parents[1]/"build/q716"
INTRO=("Classify the C function below. Both arguments are unsigned integers. "
       "Pick the correct label. Answer with only A or B.\n")
CHOICES=(("x>y?x:y","max","min"),("x<y?x:y","min","max"),
         ("x&y","bitwise AND","bitwise OR"),("x|y","bitwise OR","bitwise AND"))
NAMES=("decode","boundary",*(f"pair{i}" for i in range(5)))


def tasks():
    records=[]
    for code,right,wrong in CHOICES:
        for i,(a,b) in enumerate(((right,wrong),(wrong,right))):
            text=INTRO+f"return {code};\nA: {a}\nB: {b}"
            records.append(dict(task=text,limit=1,expected="AB"[i]))
    return records


def previous(file):
    return [json.loads(s) for s in (HERE/(file+".jsonl")).read_text().splitlines()]


def plan(name):
    """Match request order across both policies, resetting both groups at start."""
    if name=="decode":
        return [(i,i==0) for i in range(5)]
    if name=="boundary":
        return [(task,i in (0,6)) for i,task in enumerate((4,4,2,1,3,0,0))]
    if name not in NAMES:
        raise ValueError("unknown case")
    turn=int(name[-1])
    order=[2*((i+turn)%4)+((turn+j+i)%2) for i in range(4) for j in range(2)]
    return [(task,i==0 or cold) for cold in (turn%2==0,turn%2!=0)
            for i,task in enumerate(order)]


def requests(name):
    data=(previous("quad_decode") if name=="decode" else
          previous("prefill_tasks") if name=="boundary" else tasks())
    return [dict(task=data[i]["task"],limit=data[i]["limit"],reset=reset)
            for i,reset in plan(name)]


def save(path,items):
    path.write_text("".join(json.dumps(item)+"\n" for item in items))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--reference",action="store_true")
    args=parser.parse_args()
    OUT.mkdir(exist_ok=True,parents=True)
    save(OUT/"tasks.jsonl",tasks())
    for name in NAMES:
        items=requests(name)
        save(OUT/f"{name}.input.jsonl",items)
        print(name,sum(q["limit"] for q in items))
    if args.reference:
        from window_reference import generate
        generate(OUT/"tasks.jsonl",OUT)
