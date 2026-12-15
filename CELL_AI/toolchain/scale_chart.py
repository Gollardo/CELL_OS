"""Audit A05-13 independently of the PS3 and redraw the scaling report."""
import context_report
import hybrid
import report
import scale
import spu
import team_blocks
from attention_chart import BASE, BLUE, GOLD, GREEN, INK, SOFT, canvas, fmt
from hybrid_chart import archive, bar, finish


def validate(check,gen,ctx):
    scale.validate(check)
    if (check["build"]["kind"]!="scale" or check["previous"]["build"]["kind"]!="split3"
            or any(check["previous"]["hashes"][k]!=v for k,v in scale.PIN.items())
            or check["previous"]["hashes"]["quick.asm"]!=check["hashes"]["quick.asm"]):
        raise ValueError("control changed")
    for run,mode in ((gen,"generation"),(ctx["offload"],"context")):
        if (run["experiment"]!=mode or run["validation"]!=check["id"] or
                any(run[k]!=check[k] for k in ("hashes","build","ppe","previous","checks"))):
            raise ValueError("different validation")
        if [b["round"] for b in run["blocks"] if b["accepted"]]!=list(range(1,6)):
            raise ValueError("missing round")
        for b in run["blocks"]:
            if b["accepted"]==team_blocks.audit_block(b):
                raise ValueError("invalid round")
    if gen["output_sha256"]!=dict(ppe=spu.PPE.split()[0],spu=spu.OUTPUT.split()[0],text=hybrid.TEXT):
        raise ValueError("different output")
    context_report.verify_context(ctx)
    if ctx["spu_checks"][-1]!=check["checks"][0]["digest"]:
        raise ValueError("different replay")
    for name in scale.NAMES:
        for mode in ("cold","warm"):
            key=f"PS3/{name}/{mode}"
            rows=gen["series"][key]
            if len(rows)!=5 or report.aggregate(rows)!=gen["stats"][key]:
                raise ValueError("bad generation")
            for r in rows:
                report.check_metrics(r)
                report.check_cache(r,mode)
                if (mode=="warm" and r["major"]) or any(r["delta_"+k] for k in hybrid.PAGING):
                    raise ValueError("paging")
            if name not in ("ref","spu6b"):
                pairs=report.paired_decode(gen["series"][f"PS3/spu6b/{mode}"],rows)
                if gen["comparison"][key]["paired_to_stable"]!=pairs:
                    raise ValueError("different pairs")
        batch=ctx["series"][name]
        for r in batch:
            if any(r[k]!=v for k,v in context_report.analyze(r).items()):
                raise ValueError("wrong replay metric")
        if len(batch)!=5 or report.aggregate(batch)!=ctx["stats"][name]:
            raise ValueError("wrong replay summary")
        if name!="spu6b" and ctx["comparison"][name]!=context_report.paired_rates(batch,ctx["series"]["spu6b"]):
            raise ValueError("wrong replay comparison")


def draw(check,gen,ctx,path):
    validate(check,gen,ctx)
    line,label,divider=canvas(638)
    label(36,43,"CELL.ACCELERATOR    /    A05-13    /    PS3",17,GREEN,True)
    label(1004,43,"TinyStories 15M   ·   FP32",17,SOFT,end=True)
    label(36,97,"Сколько SPU нужно классификатору",35,INK,True)
    label(36,138,"Пять раундов   ·   медианы   ·   выше лучше",19,SOFT)
    divider(162)
    label(36,200,"Вычислитель",18,SOFT,True)
    label(278,200,"Генерация, токенов/с",18,SOFT,True)
    label(1004,200,"256 позиций, поз/с",18,SOFT,True,True)
    rates=[]
    for i,name in enumerate(scale.NAMES):
        m=gen["stats"][f"PS3/{name}/warm"]["decode_tps"]
        rates.append(m["median"])
        y=236+46*i
        color=SOFT if not i else GOLD if i==1 else GREEN if i==6 else BLUE
        title=("Исходный PPE","PPE  ·  AltiVec")[i] if i<2 else f"PPE + {i} SPU"
        label(36,y+7,title,20,INK,i==6)
        bar(line,278,y,9*m["median"],color)
        label(775,y+7,fmt(m["median"]),22,color,True,True)
        label(1004,y+7,fmt(ctx["stats"][name]["positions_s"]["median"]),21,INK,True,True)
    divider(548)
    label(36,582,"Переход с шести SPU на пять снижает скорость генерации на "+fmt(100*(1-rates[5]/rates[6]))+"%.",20,GREEN,True)
    label(36,615,"64 токена при прогретом кэше. Справа отдельный тест на фиксированной последовательности.",17,SOFT)
    finish(line,path)


if __name__=="__main__":
    draw(*(archive(k) for k in ("A05-13V","A05-13","A05-13L")),BASE/"A05-13/scale.svg")
