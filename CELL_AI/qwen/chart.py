"""Redraw both Qwen comparisons using only archived measurements."""
import sys
import json
from pathlib import Path
import audit

sys.path.insert(0,str(audit.ROOT/"toolchain"))
from attention_chart import BASE, BLUE, GOLD, GREEN, INK, SOFT, canvas, fmt
from hybrid_chart import finish,bar

ROSE="#ff9d98"
TITLES={"scalar":"PPE · скалярный","optimized":"PPE · AltiVec","spu":"PPE + 6 SPU"}


def verify(a,b):
    if (a["reference"]!=b["reference"] or a["host"]!=b["host"] or
            a["reference"]["output"]!=[16,15,17,19,151645] or len(a["reference"]["input"])!=18 or
            a["modes"]!=list(audit.MODES) or b["modes"]!=["spu","expanded"]):
        raise ValueError("different experiments")
    for d in (a,b):
        if d["stats"]!=audit.audit(d):
            raise ValueError("inconsistent results")
    if len({r["logits"]["sha256"] for d in (a,b) for r in d["runs"] if r["mode"] in ("spu","expanded")})!=1:
        raise ValueError("different SPU results")
    if len({r["hidden"]["sha256"] for d in (a,b) for r in d["runs"]})!=1:
        raise ValueError("different intermediate states")


def draw(a,b,path):
    verify(a,b)
    def med(data,k,field):
        return data["stats"][k][field]["median"]
    line,label,divider=canvas(888)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q00-01  +  Q06-01",17,GREEN,True)
    label(1004,43,"BF16   ·   вычисления FP32",17,SOFT,end=True)
    label(36,96,"Qwen2.5-Coder-0.5B-Instruct",37,INK,True)
    label(36,136,"print(2**10)    →    1024      ·      18 входных токенов, 4 цифры и конец ответа",19,SOFT)
    divider(162)
    label(36,201,"Один шаг генерации, с",23,INK,True)
    label(1004,201,"Меньше лучше",17,SOFT,end=True)
    parts=(("decode_io","Чтение",BLUE),("decode_unpack","BF16 → FP32",GOLD),
           ("decode_body","Матрицы слоёв",GREEN),("decode_head","Классификатор",ROSE),
           ("decode_other","Прочее",SOFT))
    for (key,name,color),x in zip(parts,(36,196,396,640,880)):
        line.append(f'<rect x="{x}" y="226" width="15" height="15" rx="3" fill="{color}"/>')
        label(x+23,240,name,17,SOFT)
    def row(data,key,name,y):
        # The whole bar is the median interval. Segments are from that same physical run.
        value=med(data,key,"decode_seconds")
        runs=[r["metrics"] for r in data["runs"] if r["mode"]==key]
        m=min(runs,key=lambda r:abs(r["decode_seconds"]-value))
        if m["decode_seconds"]!=value:
            raise ValueError("this chart requires an observed median")
        label(36,y+7,name,19,INK,True)
        x=275
        for field,_,color in parts:
            width=m[field]*30
            line.append(f'<rect x="{x:.3f}" y="{y-16}" width="{width:.3f}" height="32" fill="{color}"/>')
            if width>66:
                label(x+width/2+17,y+6,fmt(m[field],2),16,"#10212a",True,True)
            x+=width
        label(1004,y+7,fmt(value)+" с",22,INK,True,True)
    for i,k in enumerate(a["modes"]):
        row(a,k,TITLES[k],285+53*i)
    divider(433)
    label(36,474,"Только выходной слой, мс",22,INK,True)
    label(1004,474,"Первый токен, с",18,SOFT,True,True)
    for i,k in enumerate(a["modes"]):
        y=512+i*41
        label(36,y+6,TITLES[k],19,INK)
        head=1000*med(a,k,"decode_head")
        bar(line,275,y,head*0.34,ROSE)
        label(805,y+7,fmt(head,1),20,INK,True,True)
        label(1004,y+7,fmt(med(a,k,"ttft_s")),20,INK,True,True)
    divider(629)
    label(36,672,"Отдельный опыт  ·  распаковка весов на PPE",22,INK,True)
    label(1004,672,"Те же шесть SPU",17,SOFT,end=True)
    row(b,"spu","Обычная",712)
    row(b,"expanded","AltiVec",761)
    gain=100*(med(b,"expanded","decode_tps")/med(b,"spu","decode_tps")-1)
    label(36,816,"Скорость генерации при векторной распаковке  "+("+" if gain>0 else "")+fmt(gain,1)+"%",21,GREEN,True)
    label(36,857,"Медианы трёх запусков. В каждом четыре шага после первой цифры, включая конец ответа.",17,SOFT)
    finish(line,path)


if __name__=="__main__":
    a,b=[json.loads((BASE/k/"summary.json").read_text()) for k in ("Q00-01","Q06-01")]
    draw(a,b,BASE/"Q00-01/qwen.svg")
