"""Plot projection latency, generation and context from accepted A05 series."""
import argparse
import context_report
import hybrid
import report
import spu
from attention_chart import BASE, BLUE, GOLD, GREEN, INK, SOFT, canvas, fmt
from hybrid_chart import archive, bar, finish


def validate(head,check,gen,ctx):
    if head["mode"]!="pipeline" or spu.analyze(head)!=head["stats"]:
        raise ValueError("unverified head")
    hybrid.validate(check)
    if (head["hashes"]["pipeline.asm"]!=check["hashes"]["pipeline.asm"] or
            head["hashes"]["mapped.asm"]!=check["hashes"]["mapped.asm"]):
        raise ValueError("SPU code changed")
    if len(gen["series"])!=8 or gen["roles"]!=dict(baseline="ref",stable="spu6",candidate="spu6p"):
        raise ValueError("unexpected generation variants")
    if (check["build"]["kind"]!="pipelined" or
            gen["output_sha256"]!=dict(ppe=spu.PPE.split()[0],spu=spu.OUTPUT.split()[0],text=hybrid.TEXT)):
        raise ValueError("wrong variant or output")
    for run in (gen,ctx["offload"]):
        if (run["validation"]!=check["id"] or
                any(run[k]!=check[k] for k in ("checks","hashes","build","ppe")) or
                any(run["previous"]["hashes"][k]!=v for k,v in hybrid.CONTROL.items())):
            raise ValueError("unmatched control or build")
    context_report.verify_context(ctx)
    if (ctx["spu_checks"][-1]!=check["checks"][0]["digest"] or
            set(ctx["series"])!=set(hybrid.PIPE_NAMES)):
        raise ValueError("replay trace")
    for name in hybrid.PIPE_NAMES:
        batch=ctx["series"][name]
        for r in batch:
            if any(r[k]!=v for k,v in context_report.analyze(r).items()):
                raise ValueError("replay rate")
        if report.aggregate(batch)!=ctx["stats"][name]:
            raise ValueError("replay stats")
        if (name!="spu6p" and ctx["comparison"][name]!=
                context_report.paired_rates(batch,ctx["series"]["spu6p"])):
            raise ValueError("replay comparison")
        for cache in ("cold","warm"):
            key=f"PS3/{name}/{cache}"
            batch=gen["series"][key]
            if len(batch)!=5 or report.aggregate(batch)!=gen["stats"][key]:
                raise ValueError("generation stats")
            stable=gen["series"][f"PS3/spu6/{cache}"]
            if name=="spu6p" and gen["comparison"][key]["paired_to_stable"]!=report.paired_decode(stable,batch):
                raise ValueError("decode comparison")
            for r in batch:
                report.check_metrics(r)
                report.check_cache(r,cache)
                if (cache=="warm" and r["major"]) or any(r["delta_"+k] for k in hybrid.PAGING):
                    raise ValueError("paging")


def draw(head,check,gen,ctx,path):
    validate(head,check,gen,ctx)
    def metric(name,key="decode_tps"):
        return gen["stats"][f"PS3/{name}/warm"][key]
    def latency(name):
        return head["stats"][name]["ms"]["median"]
    old,new=(metric(k)["median"] for k in ("spu6","spu6p"))
    line,label,divider=canvas(1140)
    label(36,43,"CELL.ACCELERATOR    /    PHASE 05    /    "+gen["id"],17,GREEN,True)
    label(1004,43,"PS3   ·   TinyStories 15M FP32",17,SOFT,end=True)
    label(36,98,"Двойная буферизация на шести SPU",35,INK,True)
    label(36,137,"Один блок весов загружается, пока SPU обрабатывает предыдущий.",21,SOFT)
    divider(165)
    items=[("ref","PPE  ·  исходный",SOFT),("class8","PPE  ·  class8",GOLD),
           ("spu6","6 SPU  ·  1 буфер",BLUE),("spu6p","6 SPU  ·  2 буфера",GREEN)]
    label(36,205,"Генерация, токенов/с",19,INK,True)
    label(796,205,"Медиана",17,SOFT,True,True)
    label(1004,205,"Мин. – макс.",17,SOFT,True,True)
    scale=413/max(metric(n)["max"] for n,_,_ in items)
    for i,(name,title,col) in enumerate(items):
        y=248+44*i
        v=metric(name)
        label(36,y+7,title,20,INK,True)
        bar(line,268,y,scale*v["median"],col)
        label(796,y+7,fmt(v["median"]),22,col,True,True)
        label(1004,y+7,fmt(v["min"])+"–"+fmt(v["max"]),18,SOFT,False,True)
    divider(418)
    label(36,458,"Классификатор, мс",19,SOFT,True)
    label(372,458,"Скорость генерации",19,SOFT,True)
    label(712,458,"К исходному PPE",19,SOFT,True)
    label(36,502,fmt(latency("spu6m64"))+" → "+fmt(latency("spu6p64")),32,GREEN,True)
    label(372,502,("+" if new>=old else "")+fmt(100*(new/old-1))+"%",32,GREEN,True)
    label(712,502,fmt(new/metric("ref")["median"])+"×",32,GREEN,True)
    divider(535)
    for x,s in [(36,"Медианы"),(429,"1-й токен, с"),(611,"Всего, с"),(788,"RSS, МиБ"),(1004,"256 поз., поз/с")]:
        label(x,576,s,18,SOFT,True,x!=36)
    for i,(name,title,col) in enumerate(items):
        y=620+40*i
        label(36,y,title,19,col,True)
        for x,m in [(429,"ttft_s"),(611,"wall_s"),(788,"maxrss_kib")]:
            val=metric(name,m)["median"]
            label(x,y,fmt(val/1024) if x==788 else fmt(val,3),20,INK,end=True)
        label(1004,y,fmt(ctx["stats"][name]["positions_s"]["median"]),20,INK,end=True)
    divider(774)
    label(36,815,"Классификатор с двумя буферами",20,INK,True)
    label(1004,815,"Время, мс   ·   меньше лучше",18,SOFT,end=True)
    for n in range(1,7):
        x=38+164*(n-1)
        ms=latency(f"spu{n}p64")
        h=3*ms
        color=GREEN if n==6 else BLUE
        line.append(f'<rect x="{x}" y="{950-h:.2f}" width="137" height="{h:.2f}" rx="3" fill="{color}"/>')
        label(x,940-h,fmt(ms),19,INK,True)
        label(x,977,f"{n} SPU",18,SOFT)
    divider(998)
    label(36,1035,"Генерация  ·  64 токена, прогретый кэш, по 5 запусков. Текст и ID совпали.",18,SOFT)
    label(36,1072,"Классификатор  ·  13 пар. Изменилось только расписание DMA.",18,SOFT)
    label(36,1109,"Контекст  ·  5 проходов по 256 позициям. Учитывается только время forward.",18,SOFT)
    finish(line,path)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("ids",nargs=4,help="head, validation, generation and context series")
    args=p.parse_args()
    draw(*(archive(uid) for uid in args.ids),BASE/args.ids[2]/"pipeline.svg")
