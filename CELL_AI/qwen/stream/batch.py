"""Bounded groups of independent greedy requests. A batch is an explicit
array on one line. There is no implicit wait to fill unused lanes."""
import json
import math
from tuning import match_recycle

EOS=(151643,151645)


def parse(line,encode,per,remaining,*,request_encoder=None):
    group=json.loads(line)
    if not isinstance(group,list) or not 1<=len(group)<=4:
        raise ValueError("expected an array of 1 to 4 requests")
    result=[]
    for req in group:
        if request_encoder is None:
            if not isinstance(req,dict) or not isinstance(req.get("task"),str):
                raise ValueError("expected a task string")
            ids=encode(req["task"])
        else:
            ids=request_encoder(req)
        limit=req.get("limit",min(remaining//len(group),per))
        if type(limit) is not int or not 1<=limit<=per:
            raise ValueError(f"limit must be an integer between 1 and {per}")
        if (not 1<=len(ids)<=64 or any(type(i) is not int or not 0<=i<151936 for i in ids)):
            raise ValueError("invalid input sequence")
        result.append((ids,limit))
    if sum(len(ids) for ids,_ in result)>128:
        raise ValueError("combined prompt limit is 128 tokens")
    if sum(n for _,n in result)>remaining:
        raise ValueError(f"remaining budget {remaining} tokens")
    return result


def pack(group):
    request=[len(group)]
    for ids,n in group:
        request.extend([len(ids),n,*ids])
    return (" ".join(map(str,request))+"\n").encode()


def step_ids(row,ordinal,step,lengths,limits,active):
    ids=row.get("ids")
    if (row.get("task")!=ordinal or row.get("step")!=step or row.get("prompt")!=sum(lengths)
            or row.get("lengths")!=lengths or row.get("limits")!=limits or row.get("lanes")!=active
            or row.get("positions")!=(len(active) if step else sum(lengths)) or row["bytes"] or row["replay"]
            or not math.isfinite(row["seconds"]) or row["seconds"]<=0 or not match_recycle(row,2)
            or not isinstance(ids,list) or len(ids)!=len(active)
            or any(type(i) is not int or not 0<=i<151936 for i in ids)):
        raise ValueError("unexpected batch step")
    return ids


def receive(reader,session,count):
    """Consume only fixed-size pairs belonging to a fully validated step."""
    if type(count) is not int or not 1<=count<=4:
        raise ValueError("invalid trace count")
    with (session/"steps.logits").open("ab") as logits,(session/"steps.hidden").open("ab") as hidden:
        for _ in range(count):
            for dest,n in ((logits,151936),(hidden,24*896)):
                raw=reader.read(n*4)
                if len(raw)!=n*4:
                    raise ValueError("truncated batch trace")
                dest.write(raw)


def execute(group,ordinal,used,remaining,send,event,decode,trace=None):
    lengths=[len(ids) for ids,_ in group]
    limits=[n for _,n in group]
    count=len(group)
    active=list(range(count))
    answers=[[] for _ in group]
    finish=[None]*count
    elapsed=0.
    step=0
    send(pack(group))
    while active:
        row=event()
        ids=step_ids(row,ordinal,step,lengths,limits,active)
        if trace is not None:
            trace(len(ids))
        elapsed+=row["seconds"]
        step+=1
        for lane,token in zip(active,ids):
            answers[lane].append(token)
            if token in EOS or step==limits[lane]:
                finish[lane]=elapsed
        used+=len(active)
        remaining-=len(active)
        account=event()
        if (account.get("event")!="account" or account.get("steps")!=used
                or account.get("reason")!="ok" or remaining<0):
            raise ValueError("missing batch accounting")
        active=[i for i in active if finish[i] is None]
    last=event()
    if last.get("event")!="task" or last.get("steps")!=used or last.get("reason")!="ok":
        raise ValueError("missing batch close")
    items=[dict(text=decode(ids),tokens=len(ids),finish="eos" if ids[-1] in EOS else "limit",
                computed_s=t) for ids,t in zip(answers,finish)]
    return dict(answers=items,seconds=elapsed,passes=step,remaining=remaining,
                session_hdd_read=last["hdd_read"],session_hdd_write=last["hdd_write"])
