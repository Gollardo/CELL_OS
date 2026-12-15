"""Cross-check the startup, dispatch, token generation and context trials."""
import argparse
import context_report
import hybrid
import report
import spu
import team
import team_blocks
from attention_chart import BASE, BLUE, GOLD, GREEN, INK, SOFT, canvas, fmt
from hybrid_chart import archive, bar, finish


def pairs(rows_a,rows_b,field,scale=1):
    if not rows_a or len(rows_a)!=len(rows_b):
        raise ValueError("unmatched runs")
    a,b=([r[field] for r in rows] for rows in (rows_a,rows_b))
    deltas=[(x-y)*scale for x,y in zip(a,b)]
    return dict(wins=sum(v>0 for v in deltas),n=len(deltas),delta=report.stats(deltas),
                overlap=max(a)>=min(b) and max(b)>=min(a))


def check_build(data,control,quick,split,mode):
    if (data["experiment"]!=mode or
            any(data["previous"]["hashes"][key]!=sha for key,sha in team.PIN.items())
            or data["previous"]["hashes"]["pipeline.asm"]!=control["hashes"]["pipeline.asm"]):
        raise ValueError("wrong control")
    for run,check in ((data["quick"],quick),(data,split)):
        if (run["validation"]!=check["id"] or
                any(run[k]!=check[k] for k in ("build","hashes","checks","ppe")) or
                run["hashes"]["quick.asm"]!=control["hashes"]["quick.asm"]):
            raise ValueError("different validation")
    if "blocks" in data:
        if [b["round"] for b in data["blocks"] if b["accepted"]]!=list(range(1,6)):
            raise ValueError("incomplete rounds")
        for b in data["blocks"]:
            if b["accepted"]==team_blocks.audit_block(b):
                raise ValueError("wrong block decision")
    elif any(data["before"][k]!=data["after"][k] for k in hybrid.PAGING):
        raise ValueError("session paging or OOM")


def check_generation(s,startup=False):
    names=team.NAMES[2:4] if startup else team.NAMES
    modes=("warm",) if startup else ("cold","warm")
    expected={f"PS3/{name}/{mode}" for name in names for mode in modes}
    if (set(s["series"])!=expected or
            s["output_sha256"]!=dict(ppe=spu.PPE.split()[0],spu=spu.OUTPUT.split()[0],text=hybrid.TEXT)):
        raise ValueError("different backends or outputs")
    for key,rows in s["series"].items():
        mode=key.split("/")[-1]
        if len(rows)!=(20 if startup else 5) or report.aggregate(rows)!=s["stats"][key]:
            raise ValueError("incomplete or inconsistent generation")
        for r in rows:
            report.check_metrics(r)
            report.check_cache(r,mode)
            if (mode=="warm" and r["major"]) or any(r["delta_"+k] for k in hybrid.PAGING):
                raise ValueError("paging")
        if not startup and "/ref/" not in key and "/spu6p/" not in key:
            paired=report.paired_decode(s["series"][f"PS3/spu6p/{mode}"],rows)
            if s["comparison"][key]["paired_to_stable"]!=paired:
                raise ValueError("different pairs")


def validate(head,quick,split,start,gen,ctx):
    if head["mode"]!="dispatch" or spu.analyze(head)!=head["stats"]:
        raise ValueError("unverified dispatch")
    for s,kind in ((quick,"quickstart"),(split,"split3")):
        hybrid.validate(s)
        if s["build"]["kind"]!=kind or s["checks"]!=quick["checks"]:
            raise ValueError("wrong schedule")
    for s,mode in ((start,"startup"),(gen,"generation"),(ctx["offload"],"context")):
        check_build(s,head,quick,split,mode)
    check_generation(start,True)
    check_generation(gen)
    context_report.verify_context(ctx)
    if (set(ctx["series"])!=set(team.NAMES) or
            ctx["spu_checks"][-1]!=quick["checks"][0]["digest"]):
        raise ValueError("wrong context trace")
    for name,batch in ctx["series"].items():
        for r in batch:
            if any(r[k]!=v for k,v in context_report.analyze(r).items()):
                raise ValueError("wrong replay metric")
        if report.aggregate(batch)!=ctx["stats"][name]:
            raise ValueError("wrong replay summary")
        if name!="spu6b" and ctx["comparison"][name]!=context_report.paired_rates(batch,ctx["series"]["spu6b"]):
            raise ValueError("wrong replay comparison")


def comparisons(head,start,gen,ctx):
    def micro(name):
        return [r for r in head["samples"] if r["backend"]==name]
    base,short,balanced=team.NAMES[2:]
    result={}
    for metric in ("start_ns","echo_ns"):
        result[metric]=pairs(micro("spu6p64"),micro("spu6q64"),metric)
    for name in spu.HEADS["dispatch"][4:]:
        result[name]=pairs(micro("spu6q64"),micro(name),"ns")
    def rows(s,name,mode="warm"):
        return s["series"][f"PS3/{name}/{mode}"]
    result["ttft_ms"]=pairs(rows(start,base),rows(start,short),"ttft_s",1000)
    for mode in ("cold","warm"):
        result[mode]={}
        for old,new in ((base,short),(short,balanced),(base,balanced)):
            a,b=rows(gen,old,mode),rows(gen,new,mode)
            result[mode][old+"_"+new]=report.paired_decode(a,b)
    result["short_to_balanced"]=context_report.paired_rates(ctx["series"][short],ctx["series"][balanced])
    return result


def draw(head,quick,split,start,gen,ctx,path):
    validate(head,quick,split,start,gen,ctx)
    comparison=comparisons(head,start,gen,ctx)
    line,label,divider=canvas(1164)
    label(36,43,"CELL.ACCELERATOR    /    PHASE 05    /    "+gen["id"],17,GREEN,True)
    label(1004,43,"PS3   ·   TinyStories 15M FP32",17,SOFT,end=True)
    label(36,96,"Короткий старт и балансировка шести SPU",33,INK,True)
    label(36,134,"Один контрольный обмен при запуске. Три раунда работы на выходном слое.",20,SOFT)
    divider(162)
    def metric(name,key="decode_tps"):
        return gen["stats"][f"PS3/{name}/warm"][key]
    items=list(zip(team.NAMES,("Исходный PPE","PPE  ·  class8","6 SPU  ·  A05-03B","Короткий старт","Старт + баланс"),
                   (SOFT,GOLD,BLUE,BLUE,GREEN)))
    label(36,202,"Генерация",19,INK,True)
    for x,title in ((708,"Токенов/с"),(849,"RSS, МиБ"),(1004,"Позиций/с")):
        label(x,202,title,17,SOFT,True,True)
    scale=335/max(metric(k)["max"] for k,_,_ in items)
    for i,(name,title,col) in enumerate(items):
        y=242+42*i
        label(36,y+7,title,20,INK,True)
        bar(line,245,y,scale*metric(name)["median"],col)
        label(708,y+7,fmt(metric(name)["median"]),22,col,True,True)
        label(849,y+7,fmt(metric(name,"maxrss_kib")["median"]/1024),19,INK,end=True)
        label(1004,y+7,fmt(ctx["stats"][name]["positions_s"]["median"]),19,INK,end=True)
    divider(452)
    def head_ms(k,field="ms"):
        return head["stats"][k][field]["median"]
    label(36,495,"Старт SPU  ·  48 пар",18,SOFT,True)
    label(388,495,"Классификатор",18,SOFT,True)
    label(740,495,"К прежним 6 SPU",18,SOFT,True)
    label(36,541,fmt(head_ms("spu6p64","start_ms"),1)+" → "+fmt(head_ms("spu6q64","start_ms"),1)+" мс",30,GREEN,True)
    label(388,541,fmt(head_ms("spu6q64"))+" → "+fmt(head_ms("spu6w3"))+" мс",30,GREEN,True)
    gain=100*(metric("spu6b")["median"]/metric("spu6p")["median"]-1)
    label(740,541,("+" if gain>=0 else "")+fmt(gain)+"%",30,GREEN,True)
    divider(575)
    label(36,618,"Последний раунд проекции",21,INK,True)
    label(1004,618,"Число блоков на каждом исполнителе",17,SOFT,end=True)
    for i in range(6):
        label(371+112*i,657,f"SPU {i+1}",16,SOFT,True,True)
    for i,(title,tiles,color) in enumerate([("Раньше  ·  11 раундов",[64,64,32,0,0,0],BLUE),
                                             ("Теперь  ·  3 раунда",[222]*6,GREEN)]):
        y=697+48*i
        label(36,y+7,title,19,INK,True)
        for j,count in enumerate(tiles):
            x=295+j*112
            line.append(f'<rect x="{x}" y="{y-16}" width="94" height="33" rx="4" fill="#243d48"/>')
            if count:
                line.append(f'<rect x="{x}" y="{y-16}" width="{94*count/222:.1f}" height="33" rx="4" fill="{color}" opacity=".28"/>')
            label(x+63,y+7,str(count),20,color if count else SOFT,True,True)
    label(36,798,"За всю проекцию разброс нагрузки сократился с 64 блоков до одного.",18,SOFT)
    divider(825)
    s=comparison["ttft_ms"]
    label(36,867,"Первый токен  ·  экономия в каждой паре, мс",21,INK,True)
    label(1004,867,f'{s["wins"]} из {s["n"]} быстрее',19,GREEN,True,True)
    a,b=(start["series"][f"PS3/{k}/warm"] for k in ("spu6p","spu6q"))
    deltas=[1000*(x["ttft_s"]-y["ttft_s"]) for x,y in zip(a,b)]
    scale=71/max(1,max(map(abs,deltas)))
    y=963
    line.append(f'<path d="M75 {y}h925" stroke="#68828f"/>')
    label(50,y+6,"0",16,SOFT)
    for i,delta in enumerate(deltas):
        x=83+46*i
        h=abs(delta)*scale
        fill=GREEN if delta>0 else GOLD
        top=y-h if delta>0 else y
        line.append(f'<rect x="{x}" y="{top:.1f}" width="31" height="{h:.1f}" rx="2" fill="{fill}"/>')
    label(36,1049,"Медиана парной экономии "+fmt(s["delta"]["median"])+" мс. Столбцы ниже нуля означают более долгий старт.",18,SOFT)
    divider(1073)
    label(36,1111,"Сверху медианы 5 запусков на прогретом кэше. Генерация по 64 токена.",18,SOFT)
    label(36,1140,"Позиции/с измерены отдельно на 256 входах. Первый токен проверен в 20 парах.",18,SOFT)
    finish(line,path)
    return comparison


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("ids",nargs=6,help="head, short check, split check, startup, generation, context")
    a=p.parse_args()
    folder=BASE/a.ids[4]
    summary=draw(*(archive(k) for k in a.ids),folder/"team.svg")
    report.write(folder/"pairs.json",summary)
