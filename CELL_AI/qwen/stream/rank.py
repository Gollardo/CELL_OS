"""Protocol for the PS3 single-token ranking head. Scores preserve FP32 bits."""
import math
import struct
import batch

MODES=("selected","full","paired","reverse")


def selected(mode,ordinal):
    if mode not in MODES or type(ordinal) is not int or ordinal<0:
        raise ValueError("invalid ranking mode or ordinal")
    if mode in ("full","selected"):
        return int(mode=="selected")
    return (ordinal+int(mode=="reverse"))%2


def candidate_ids(tok,labels):
    if not isinstance(labels,list) or not 2<=len(labels)<=32:
        raise ValueError("expected 2 to 32 choices")
    ids=[]
    for word in labels:
        if not isinstance(word,str) or not word.strip() or "<|" in word:
            raise ValueError("invalid choice")
        tokens=tok.encode(word,add_special_tokens=False).ids
        if (len(tokens)!=1 or type(tokens[0]) is not int or not 0<=tokens[0]<151643
                or tok.decode(tokens)!=word or tokens[0] in ids):
            raise ValueError("choices must be distinct, ordinary, single tokens with exact spelling")
        ids.extend(tokens)
    return ids


def parse(line,tok,chat,remaining,request_encoder=None):
    labels=[]
    def convert(request):
        if not isinstance(request,dict):
            raise ValueError("expected a request object")
        item=request.copy()
        labels.append(candidate_ids(tok,item.pop("choices",None)))
        if request_encoder is not None:
            return request_encoder(item)
        if set(item)-{"task","limit"} or not isinstance(item.get("task"),str):
            raise ValueError("expected a task string")
        return chat(item["task"])
    group=batch.parse(line,None,1,remaining,request_encoder=convert)
    return [(ids,c) for (ids,_),c in zip(group,labels)]


def pack(group,flag):
    payload=[len(group),flag]
    for ids,candidates in group:
        payload.extend([len(ids),1,*ids,len(candidates),*candidates])
    return (" ".join(map(str,payload))+"\n").encode()


def score(bits):
    if type(bits) is not int or not 0<=bits<2**32:
        raise ValueError("bad score bits")
    val,=struct.unpack(">f",struct.pack(">I",bits))
    if not math.isfinite(val):
        raise ValueError("nonfinite score")
    return val


def validate(group,flag,row,ordinal):
    if type(flag) is not int or flag not in (0,1) or any(
            type(row.get(k)) is not int for k in ("selected","unique_rows","copied_rows")):
        raise ValueError("invalid ranking state")
    n=len(group)
    counts=[len(c) for _,c in group]
    cids=[i for _,c in group for i in c]
    unique=len(set(cids))
    winners=batch.step_ids(row,ordinal,0,[len(ids) for ids,_ in group],[1]*n,list(range(n)))
    for k in ("counts","candidate_ids","full_ids","ties","score_bits"):
        if not isinstance(row.get(k),list) or not all(type(v) is int for v in row[k]):
            raise ValueError("invalid row array")
    if (row.get("selected")!=flag or row["counts"]!=counts or row["candidate_ids"]!=cids
            or row.get("unique_rows")!=unique or row.get("copied_rows")!=(unique if flag else 151936)
            or len(row["full_ids"])!=n or len(row["ties"])!=n or len(row["score_bits"])!=len(cids)
            or any((i!=-1 if flag else not 0<=i<151936) for i in row["full_ids"])):
        raise ValueError("unexpected head or label order")
    offset=0
    result=[]
    for a,(_,words) in enumerate(group):
        scores=[score(b) for b in row["score_bits"][offset:offset+counts[a]]]
        offset+=counts[a]
        peak=max(scores)
        top=[i for i,v in zip(words,scores) if v==peak]
        tie=len(top)>1
        if winners[a]!=min(top) or row["ties"][a]!=int(tie):
            raise ValueError("invalid winner or tie flag")
        if not flag and row["full_ids"][a] in words and row["full_ids"][a] not in top:
            raise ValueError("full argmax disagrees with scores")
        result.append((None if tie else winners[a],scores))
    return result


def receive(reader,session,count):
    if type(count) is not int or not 1<=count<=4:
        raise ValueError("bad hidden count")
    n=count*24*896*4
    raw=reader.read(n)
    if len(raw)!=n:
        raise ValueError("truncated rank trace")
    with (session/"steps.hidden").open("ab") as out:
        out.write(raw)


def execute(group,mode,ordinal,used,remaining,send,event,decode,trace=None):
    flag=selected(mode,ordinal)
    send(pack(group,flag))
    row=event()
    choices=validate(group,flag,row,ordinal)
    if trace is not None:
        trace(len(group))
    used+=len(group)
    remaining-=len(group)
    for name in ("account","task"):
        mark=event()
        if (mark.get("event")!=name or mark.get("steps")!=used or mark.get("reason")!="ok" or remaining<0):
            raise ValueError("missing rank accounting")
    answers=[]
    for top,scores in choices:
        order=sorted(scores,reverse=True)
        answers.append(dict(text=decode([top]) if top is not None else None,
                            finish="choice" if top is not None else "tie",
                            scores=scores,margin=order[0]-order[1]))
    return dict(answers=answers,seconds=row["seconds"],remaining=remaining,
                head="selected" if flag else "full",unique_rows=row["unique_rows"],
                session_hdd_read=mark["hdd_read"],session_hdd_write=mark["hdd_write"])
