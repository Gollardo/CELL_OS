"""Plot measured decode intervals, keeping quality and disk budgets visible."""
import json
import sys
import audit

sys.path.insert(0,str(audit.BUILD.parents[1]/"toolchain"))
from attention_chart import BASE, BLUE, GOLD, GREEN, INK, SOFT, canvas, fmt
from hybrid_chart import finish,bar


def draw(data,dest):
    if data["summary"]!=audit.aggregate(data["trials"]):
        raise ValueError("invalid results")
    live=data["live"]
    if live["metrics"]!=audit.metrics(audit.audit_rows(live["events"][1:-2])):
        raise ValueError("invalid live results")
    line,label,divider=canvas(905)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct",17,SOFT,end=True)
    label(36,99,"Сколько данных читает PS3 за токен",35,INK,True)
    label(36,142,"Время после первого токена   ·   справа объём чтения файла весов за шаг",18,SOFT)
    divider(170)
    label(36,207,"Режим",18,SOFT,True)
    label(363,207,"Время, с   ·   меньше лучше",18,SOFT,True)
    label(1004,207,"Веса, МБ",18,SOFT,True,True)
    for i,(name,key) in enumerate((("BF16 · чтение заранее","bf-pipe"),("INT8 · чтение заранее","int8"),
                        ("INT4 · исходный порядок","orig"),("INT4 · по порядку слоёв","seq"),
                        ("INT4 · чтение заранее","pipe"),("INT4 · в памяти","memory"))):
        y=248+i*48
        sec=data["summary"][key]["seconds"]["median"]
        trial=data["trials"][key+"-1" if key in ("orig","seq","pipe") else key]
        mb=next(x["bytes"] for x in trial["events"] if x.get("step")==1)/1e6
        color=GREEN if key=="memory" else GOLD if key=="pipe" else BLUE
        label(36,y+7,name,19,INK,key=="memory")
        bar(line,363,y,28*sec,color)
        label(816,y+7,fmt(sec),20,INK,True,True)
        label(1004,y+7,fmt(mb,1) if mb else "0",20,color,True,True)
    divider(529)
    label(36,568,"Сеанс из шести запросов  ·  INT4 со знаковым масштабом",23,INK,True)
    label(36,602,"Веса переданы один раз по SSH. Все следующие запросы используют ту же копию.",18,SOFT)
    end=live["events"][-3]
    for x,num,desc in ((36,str(end["steps"]),"выходных токенов"),(347,fmt(live["metrics"]["seconds"])+" с","на токен после первого"),
                       (712,str(end["hdd_read"])+" Б","чтения HDD при расчёте")):
        label(x,670,num,40,GREEN,True)
        label(x,705,desc,18,SOFT)
    divider(739)
    label(36,779,"Качество  ·  совпадения с BF16 на 13 контрольных позициях",21,INK,True)
    for x,name,m in ((36,"INT8",data["quality"][1]),(342,"INT4",data["quality"][2]),
                     (656,"INT4 · со знаком",data["screen"][2])):
        label(x,824,name+"    "+str(m["same_top"])+"/13",20,GREEN if m["same_top"]==13 else GOLD,True)
    label(36,873,"Три прогона для дискового INT4. Остальные режимы — короткие одиночные проверки.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-03"
    draw(json.loads((d/"summary.json").read_text()),d/"stream.svg")
