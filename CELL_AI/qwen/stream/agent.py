"""Private persistent inference session. Accept plain prompts or JSON lines."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tarfile
import time
from stage import ssh,BUILD
from tuning import WARM, RECYCLE, schedule_index, match_warm, match_recycle

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
try:
    import ask
finally:
    # Preserve the stream tools' own audit.py when importing this client.
    sys.path.pop(0)
LIVE=BUILD.parent/"qresident"
SCRIPT=Path(__file__).with_name("memory.sh").read_text()


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def count(n,high):
    if type(n) is not int or not 1<=n<=high:
        raise ValueError(f"expected an integer between 1 and {high}")
    return n


def common_prefix(previous,current,reset):
    if reset:
        return 0
    upto=min(len(previous),len(current)-1)
    return next((i for i in range(upto) if previous[i]!=current[i]),upto)


def predict(size,steps,prompt=64):
    # At most one 64-token prompt per generated token, including early stops.
    return steps*(size+prompt*1792)


def upload(proc,exe,model):
    proc.stdin.write(exe)
    proc.stdin.flush()
    if proc.stdout.readline(128)!=b"CELL_AI_UPLOAD_READY\n":
        raise RuntimeError("PS3 did not confirm upload permission, no weights sent")
    with model.open("rb") as f:
        shutil.copyfileobj(f,proc.stdin,128*1024)
    proc.stdin.flush()


def status():
    sessions=sorted((LIVE/"sessions").glob("*/events.jsonl"),key=lambda p:p.stat().st_mtime)
    if not sessions:
        print(json.dumps({"state":"no sessions"}))
        return
    path=sessions[-1]
    events=[]
    with path.open() as file:
        for line in file:
            if line.endswith("\n"):
                events.append(json.loads(line))
    if not events:
        print(json.dumps({"state":"starting"}))
        return
    units=[r for r in events if "hdd_read" in r]
    last=units[-1] if units else {}
    closed=events[-1].get("event")=="closed"
    print(json.dumps(dict(session=path.parent.name,client_pid=events[0]["pid"],
        last_event=events[-1].get("event","step"),closed=closed,exit=events[-1].get("status"),
        tasks=sum(r.get("event")=="task" for r in events),
        remaining=events[0]["budget"]-last.get("steps",0),counters=last),indent=2))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--tokens",type=int,help="total output budget for all requests (default 64)")
    parser.add_argument("--limit",type=int,help="maximum output per task (default 8)")
    parser.add_argument("--seconds",type=int,default=900,help="includes transfer and idle time")
    parser.add_argument("--jsonl",action="store_true")
    parser.add_argument("--fim",action="store_true",
                        help="Q09-03, one-token code insertion in batch or ranking mode")
    parser.add_argument("--trace",action="store_true",help="lab only, store vectors, scores and token IDs")
    parser.add_argument("--status",action="store_true",help="show latest local session checkpoint")
    parser.add_argument("--estimate",action="store_true")
    window=parser.add_mutually_exclusive_group()
    window.add_argument("--window",choices=("192","184","176","184-next"),
                        help="Q07-04 build and pageout zone in MiB, -next enables prefetch")
    window.add_argument("--window-replay",action="store_true",
                        help="short Q07-04 lab replay of a fixed position, no user tasks")
    caps=("0","128","256","384","all")
    window.add_argument("--prefetch-pages",choices=caps,
                        help="Q07-05, maximum pages touched per tensor at 192 MiB")
    window.add_argument("--prefetch-probe",choices=caps,
                        help="Q07-05, fixed answer and five repeats of one position")
    window.add_argument("--prefill",choices=("scalar","shared","tile","tile-reg"),
                        help="Q07-06, prefill kernel at the 384-page budget")
    window.add_argument("--spu-body",choices=("prefill","all"),
                        help="Q07-07, six SPUs on the transformer at the 384-page budget")
    window.add_argument("--spu-int4",choices=("body","all"),
                        help="Q07-08, unpack signed INT4 in SPU local store")
    window.add_argument("--resident-unpack",choices=("ppe","body","all","keeper"),
                        help="Q07-08 unpacker or Q07-09 immutable mapping, without prefetch")
    window.add_argument("--keeper-probe",action="store_true",
                        help="Q07-10, five interleaved rounds of page budgets on one decode position")
    window.add_argument("--keeper-prefetch",choices=caps,
                        help="Q07-10, immutable swap mapping and bounded prefetch")
    window.add_argument("--lead-probe",action="store_true",
                        help="Q07-11, 25 replays at increasing read-ahead distances")
    window.add_argument("--lead-mib",choices=("4","6","8","12"),
                        help="Q07-11, fixed lead in 1 MiB chunks")
    window.add_argument("--warm-probe",action="store_true",
                        help="Q07-12, 25 replays using five ways to read pages")
    window.add_argument("--warm",choices=WARM,
                        help="Q07-12, page loading policy at a fixed 6 MiB lead")
    window.add_argument("--recycle-probe",action="store_true",
                        help="Q07-13, 25 decode replays over five eviction thresholds")
    window.add_argument("--recycle-mib",choices=tuple(map(str,RECYCLE)),
                        help="Q07-13, touch prefill and populate decode with bounded eviction")
    window.add_argument("--rsx-control",action="store_true",
                        help="Q08-01, ps3vram counters on the Q07-09 path without a prefetch thread")
    window.add_argument("--rsx-stats",action="store_true",
                        help="Q08-01, system ps3vram cache counters around each metered pass")
    window.add_argument("--meter",action="store_true",
                        help="Q07-14, report process I/O alongside HDD and swap counters")
    window.add_argument("--batch",action="store_true",
                        help="Q07-15, JSON arrays of 1 to 4 independent tasks per line")
    window.add_argument("--batch-wire",action="store_true",
                        help="Q07-15 lab mode, batch with full traces sent after each pass")
    window.add_argument("--rank",choices=("selected","full","paired","reverse"),
                        help="Q07-17, score 2 to 32 exact tokens per task. Paired modes alternate heads.")
    window.add_argument("--prefix",action="store_true",
                        help="Q07-16, reuse matching KV rows from the preceding prompt in this session")
    opts=parser.parse_args()
    if opts.rsx_control:
        opts.resident_unpack="keeper"
    if opts.prefix or opts.rsx_stats:
        opts.meter=True
    if opts.batch_wire:
        opts.trace=opts.batch=True
    if opts.rank:
        if opts.limit not in (None,1):
            parser.error("--rank scores one position per task")
        opts.limit=1
        opts.batch=True
        if opts.trace and opts.tokens is None:
            opts.tokens=32
    if opts.fim:
        if not opts.batch or opts.limit not in (None,1):
            parser.error("--fim requires --batch, --batch-wire or --rank and a one-token limit")
        opts.limit=1
    if opts.batch:
        opts.meter=opts.jsonl=True
    if opts.meter:
        opts.recycle_mib="2"
    recycle=opts.recycle_probe or opts.recycle_mib is not None
    warm=recycle or opts.warm_probe or opts.warm is not None
    lead=warm or opts.lead_probe or opts.lead_mib is not None
    scan=lead or opts.keeper_probe or opts.keeper_prefetch is not None
    if opts.keeper_probe or opts.lead_probe or opts.warm_probe or opts.recycle_probe:
        opts.window_replay=True
    pages=opts.prefetch_probe or opts.prefetch_pages or opts.keeper_prefetch
    if opts.prefill or opts.spu_body or opts.spu_int4:
        pages="384"
    lab=opts.prefetch_probe is not None
    if lab:
        if ((opts.tokens is not None and opts.tokens<11) or
                (opts.limit is not None and opts.limit<6)):
            parser.error("probe needs 11 steps total and up to 6 per request")
        opts.trace=True
        opts.jsonl=False
        opts.tokens=11
        opts.limit=6
        opts.seconds=min(opts.seconds,200)
    if pages is not None:
        opts.window=("probe-" if lab else "pages-")+pages
    if opts.recycle_mib:
        opts.window="recycle-"+opts.recycle_mib
        pages="all"
    if opts.warm:
        opts.window="warm-"+opts.warm
        pages="all"
    if opts.lead_mib:
        opts.window="lead-"+opts.lead_mib
        pages="all"
    if opts.resident_unpack:
        # Keep the original resident schedule: no reader, no prefaulting.
        # Always verify the selected image, including the PPE-unpack control.
        opts.window="resident"
        pages="0"
        if opts.resident_unpack=="ppe":
            opts.spu_body="all"
        else:
            opts.spu_int4="all" if opts.resident_unpack=="keeper" else opts.resident_unpack
    if opts.window_replay:
        steps=26 if scan else 21
        if any(v is not None and v<steps for v in (opts.tokens,opts.limit)):
            parser.error(f"replay needs {steps} steps, explicit limits cannot be smaller")
        opts.window="replay"
        opts.trace=True
        opts.jsonl=False
        opts.tokens=opts.limit=steps
        opts.seconds=min(opts.seconds,240)
    else:
        if opts.tokens is None:
            opts.tokens=64
        if opts.limit is None:
            opts.limit=8
    if opts.status:
        status()
        return
    remaining=count(opts.tokens,32 if opts.trace else 65536)
    per=count(opts.limit,32)
    seconds=count(opts.seconds,3600)
    if opts.estimate:
        modes=json.loads((BUILD/"pack.json").read_text())["modes"]
        for key in ("seq16","seq8","seq4"):
            print(key,"logical read upper bound",predict(modes[key]["bytes"],remaining))
        print("RAM session: 262560000 network bytes for weights, 0 file bytes for weights")
        return
    from tokenizers import Tokenizer
    tok_bytes=(ask.MODEL/"tokenizer.json").read_bytes()
    if digest(tok_bytes)!=ask.TOKENIZER:
        raise ValueError("unexpected tokenizer")
    tok=Tokenizer.from_str(tok_bytes.decode())
    binary=LIVE.parent/"q704" if opts.window else LIVE
    if pages is not None:
        binary=LIVE.parent/"q705"
    if opts.prefill:
        binary=LIVE.parent/"q706"/opts.prefill
    if opts.spu_body:
        binary=LIVE.parent/"q707"/("quad-all" if opts.spu_body=="all" else "quad")
    if opts.spu_int4:
        binary=LIVE.parent/"q708"/("packed-all" if opts.spu_int4=="all" else "packed")
    keep=opts.resident_unpack=="keeper" or scan
    if scan:
        opts.spu_int4="all"
        binary=LIVE.parent/("q711/packed-lead" if lead else "q710/packed-scan")
        if warm:
            binary=LIVE.parent/("q713/packed-recycle" if recycle else "q712/packed-warm")
        if opts.meter:
            binary=LIVE.parent/("q715/packed-multi" if opts.batch else "q714/packed-meter")
            if opts.prefix:
                binary=LIVE.parent/"q716/packed-prefix"
            if opts.rsx_stats:
                binary=LIVE.parent/"q801/packed-rsx"
            if opts.batch_wire:
                binary=LIVE.parent/"q715/packed-wire"
            if opts.rank:
                binary=LIVE.parent/"q717/packed-rank"
    elif keep:
        binary=LIVE.parent/("q801/packed-rsx-control" if opts.rsx_control else "q709/packed-keeper")
    exe=(binary/"stream").read_bytes()
    sha=digest(exe)
    if sha+"  stream" not in (binary/"stream.compiler").read_text().splitlines():
        raise ValueError("unexpected executable")
    if opts.prefill:
        batch={"scalar":1,"shared":2,"tile":3,"tile-reg":4}[opts.prefill]
        if f"-DCELL_BATCH={batch}" not in (binary/"stream.compiler").read_text().split():
            raise ValueError("unexpected prefill mode")
    if opts.spu_body:
        import quad_test
        prog=(binary.parent/"quad.spu").read_bytes()
        quad_test.check_program(prog)
        number=2 if opts.spu_body=="all" else 1
        if prog not in exe or f"-DCELL_QUAD={number}" not in (binary/"stream.compiler").read_text().split():
            raise ValueError("unexpected SPU body mode")
    if opts.spu_int4:
        import packed_test
        prog=(packed_test.OUT/"packed.spu").read_bytes()
        packed_test.check_program(prog)
        number=2 if opts.spu_int4=="all" else 1
        flags=(binary/"stream.compiler").read_text().split()
        if (("-DCELL_KEEPER" in flags)!=keep or ("-DCELL_SCAN" in flags)!=scan
                or ("-DCELL_LEAD" in flags)!=lead or ("-DCELL_WARM" in flags)!=warm
                or ("-DCELL_RECYCLE" in flags)!=recycle or ("-DCELL_METER" in flags)!=(opts.meter or opts.rsx_control)
                or ("-DCELL_MULTI" in flags)!=opts.batch
                or ("-DCELL_WIRETRACE" in flags)!=opts.batch_wire
                or ("-DCELL_RANK" in flags)!=bool(opts.rank)
                or ("-DCELL_RSX_STATS" in flags)!=bool(opts.rsx_stats or opts.rsx_control or opts.rank)
                or ("-DCELL_PREFIX" in flags)!=opts.prefix):
            raise ValueError("unexpected immutable mapping mode")
        if prog not in exe or f"-DCELL_PACKED={number}" not in flags or "-DCELL_QUAD=2" not in flags:
            raise ValueError("unexpected SPU INT4 mode")
    model=LIVE/"signed.weights"
    info=json.loads((LIVE/"signed.json").read_text())
    if info["bytes"]!=262560000 or model.stat().st_size!=info["bytes"]:
        raise ValueError("unexpected weight size")
    with model.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=info["sha256"]:
            raise ValueError("unexpected weight hash")
    if not os.environ.get("CELL_PS3_HOST"):
        raise ValueError("CELL_PS3_HOST is required")
    session=LIVE/"sessions"/(time.strftime("%Y%m%d-%H%M%S")+"-"+str(os.getpid()))
    session.mkdir(mode=0o700,parents=True)
    print("Session",session,file=sys.stderr,flush=True)
    start=time.monotonic()
    def log(row):
        with (session/"events.jsonl").open("a") as out:
            print(json.dumps(row),file=out)
    log(dict(event="start",pid=os.getpid(),binary=sha,weights=info["sha256"],
             budget=remaining,seconds=seconds,trace=opts.trace,window=opts.window,batch=opts.batch,wire=opts.batch_wire,
             prefix=opts.prefix,fim=opts.fim,rsx_stats=bool(opts.rsx_stats or opts.rsx_control or opts.rank),
             rank=opts.rank))
    trace_code=2 if opts.batch_wire or (opts.rank and opts.trace) else int(opts.trace)
    command=ssh(SCRIPT,str(len(exe)),sha,str(seconds),str(remaining),str(trace_code),opts.window or "")
    proc=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    if opts.meter or opts.rsx_control:
        from meter import Meter
        meter=Meter()
    def event():
        line=proc.stdout.readline(8192)
        if not line:
            raise RuntimeError("session closed or timed out")
        row=json.loads(line)
        log(row if opts.trace else {k:v for k,v in row.items() if k not in
                                     ("id","ids","full_ids","candidate_ids","score_bits","ties")})
        if row.get("event") in ("abort","denied"):
            raise RuntimeError("device stop: "+row["reason"])
        if opts.meter or opts.rsx_control:
            meter.observe(row)
        return row
    def close_on_signal(signum,frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,close_on_signal)
    signal.signal(signal.SIGALRM,close_on_signal)
    signal.alarm(seconds+30)
    try:
        upload(proc,exe,model)
        if event()["event"]!="setup" or event()["event"]!="ready":
            raise ValueError("unexpected device state")
        print("Ready",round(time.monotonic()-start,2),"s",file=sys.stderr,flush=True)
        if not (lab or opts.window_replay) and sys.stdin.isatty():
            print("Введите запрос. Пустая строка завершает сеанс.",file=sys.stderr)
        if opts.batch:
            import batch
            encode_request=None
            if opts.fim:
                import fim
                def encode_request(request):
                    return fim.encode(tok,request)
            ordinal=0
            trace=(lambda n:batch.receive(proc.stdout,session,n)) if opts.batch_wire else None
            if opts.rank:
                import rank
                trace=(lambda n:rank.receive(proc.stdout,session,n)) if opts.trace else None
            def send(payload):
                proc.stdin.write(payload)
                proc.stdin.flush()
        previous=[]
        while remaining:
            repeat=lab and remaining==6
            line="print(2**10)\nOutput only." if (lab or opts.window_replay) else sys.stdin.readline()
            if not line or not line.strip():
                break
            if opts.batch:
                try:
                    if opts.rank:
                        group=rank.parse(line,tok,lambda text:ask.encode(tok,text),remaining,encode_request)
                    else:
                        group=batch.parse(line,lambda text:ask.encode(tok,text),per,remaining,
                                          request_encoder=encode_request)
                except (ValueError,TypeError) as err:
                    print(json.dumps({"error":str(err),"remaining":remaining}),flush=True)
                    continue
                if opts.rank:
                    reply=rank.execute(group,opts.rank,ordinal,opts.tokens-remaining,remaining,send,event,tok.decode,trace)
                else:
                    reply=batch.execute(group,ordinal,opts.tokens-remaining,remaining,send,event,tok.decode,trace)
                print(json.dumps(reply,ensure_ascii=False),flush=True)
                remaining=reply["remaining"]
                ordinal+=1
                continue
            try:
                query=json.loads(line) if opts.jsonl else {"task":line.rstrip("\n")}
                if not isinstance(query,dict) or not isinstance(query.get("task"),str):
                    raise ValueError("expected a task string")
                reset=query.get("reset",False)
                if opts.prefix and type(reset) is not bool:
                    raise ValueError("reset must be a boolean")
                inputs=ask.encode(tok,query["task"])
                n=(6 if repeat else 5) if lab else count(query.get("limit",min(remaining,per)),per)
                if n>remaining:
                    raise ValueError(f"remaining budget {remaining} tokens")
            except (ValueError,TypeError) as err:
                print(json.dumps({"error":str(err),"remaining":remaining}),flush=True)
                continue
            payload=[len(inputs),n,*inputs]
            if opts.prefix:
                payload.append(int(reset))
                cached=common_prefix(previous,inputs,reset)
            request=" ".join(map(str,payload))+"\n"
            proc.stdin.write(request.encode())
            proc.stdin.flush()
            ids=[]
            elapsed=0.
            while True:
                r=event()
                if r.get("event")=="task":
                    break
                if ("id" not in r or r["step"]!=len(ids) or r["prompt"]!=len(inputs)
                        or r["bytes"]!=0 or not 0<=r["id"]<151936 or len(ids)>=n):
                    raise ValueError("unexpected inference output")
                if opts.prefix and ((r["cached"],r["positions"],r["reset"])!=
                                    (0 if ids else cached,1 if ids else len(inputs)-cached,int(reset))):
                    raise ValueError("prefix schedule differs from the client")
                if recycle:
                    size=(int(opts.recycle_mib) if opts.recycle_mib and ids
                          else RECYCLE[schedule_index(len(ids))])
                    if not match_recycle(r,size):
                        raise ValueError("unexpected Q07-13 schedule")
                elif warm:
                    mode=WARM.index(opts.warm) if opts.warm else schedule_index(len(ids))
                    if not match_warm(r,mode):
                        raise ValueError("unexpected Q07-12 schedule")
                elif lead:
                    target=int(opts.lead_mib) if opts.lead_mib else (0,4,6,8,12)[schedule_index(len(ids))]
                    if (r["lead_mib"]!=target or r["zone_mib"]!=192 or r["page_cap"]!=-1
                            or not r["ahead"] or (target and (r["jobs"],r["touches"],r["largest"])!=(192,49152,256))):
                        raise ValueError("unexpected Q07-11 schedule")
                if pages is not None:
                    cap=-1 if pages=="all" else int(pages)
                    if (r["zone_mib"]!=192 or r["page_cap"]!=cap or bool(r["ahead"])!=bool(cap)
                            or bool(r["replay"])!=repeat or (cap>=0 and r["largest"]>cap)):
                        raise ValueError("unexpected page prefetch")
                    if opts.resident_unpack and (r["touches"] or r["jobs"]):
                        raise ValueError("unexpected reader in resident mode")
                elif opts.window:
                    if bool(r["replay"])!=opts.window_replay:
                        raise ValueError("unexpected replay mode")
                    if not opts.window_replay and (r["zone_mib"]!=int(opts.window[:3])
                            or bool(r["ahead"])!=opts.window.endswith("-next")):
                        raise ValueError("unexpected window")
                    if opts.keeper_probe:
                        cap=(0,128,256,384,-1)[schedule_index(len(ids))]
                        if r["zone_mib"]!=192 or r["page_cap"]!=cap or bool(r["ahead"])!=bool(cap):
                            raise ValueError("unexpected cap in Q07-10")
                    if opts.window_replay and len(ids)>1 and r["id"]!=ids[1]:
                        raise ValueError("replay changed token")
                ids.append(r["id"])
                elapsed+=r["seconds"]
                if event()["event"]!="account":
                    raise ValueError("missing accounting")
            if not ids or (len(ids)!=n and ids[-1] not in (151645,151643)):
                raise ValueError("incomplete answer")
            remaining-=len(ids)
            if lab:
                expected=[16]+[15]*5 if repeat else [16,15,17,19,151645]
                if ids!=expected:
                    raise ValueError("unexpected fixed Q07-05 output")
                print("Q07-05",pages,"repeat" if repeat else "answer",ids,flush=True)
                continue
            if opts.window_replay:
                if remaining:
                    raise ValueError("incomplete replay")
                code=13 if recycle else 12 if warm else 11 if lead else 10 if scan else 4
                print(f"Q07-{code:02} 1 prefill and {steps-1} decode replays",file=sys.stderr)
                break
            answer=tok.decode(ids)
            result=dict(text=answer,remaining=remaining,seconds=elapsed,
                        finish="eos" if ids[-1] in (151645,151643) else "limit",
                        session_hdd_read=r["hdd_read"],session_hdd_write=r["hdd_write"])
            if opts.prefix:
                previous=inputs
                result["cached_prompt_tokens"]=cached
            if opts.jsonl:
                print(json.dumps(result,ensure_ascii=False),flush=True)
            else:
                print("".join(c for c in answer if c.isprintable() or c in "\n\t"),flush=True)
                print("Осталось токенов",remaining,file=sys.stderr)
        proc.stdin.close()
        if event()["event"]!="end" or event()["event"]!="released":
            raise ValueError("missing clean shutdown")
        if opts.rank and opts.trace:
            if opts.tokens!=remaining and (session/"steps.hidden").stat().st_size!=(opts.tokens-remaining)*24*896*4:
                raise ValueError("rank trace size mismatch")
        elif opts.batch_wire:
            for name,width in (("steps.logits",151936),("steps.hidden",24*896)):
                if opts.tokens!=remaining and (session/name).stat().st_size!=(opts.tokens-remaining)*width*4:
                    raise ValueError("wire trace size mismatch")
        elif opts.trace:
            raw=proc.stdout.read(24*1024**2)
            with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
                for name,width in (("steps.logits",151936),("steps.hidden",24*896)):
                    data=tar.extractfile(name).read()
                    records=7 if lab else 2 if opts.window_replay else opts.tokens-remaining
                    if len(data)!=records*width*4:
                        raise ValueError("trace size mismatch")
                    (session/name).write_bytes(data)
        if proc.wait(timeout=20):
            raise RuntimeError("device failure")
    finally:
        signal.alarm(0)
        if proc.poll() is None:
            try:
                proc.stdin.close()
                proc.wait(timeout=12)
            except (BrokenPipeError,subprocess.TimeoutExpired):
                proc.terminate()
                proc.wait(timeout=10)
        log(dict(event="closed",status=proc.returncode,elapsed=time.monotonic()-start))


if __name__=="__main__":
    main()
