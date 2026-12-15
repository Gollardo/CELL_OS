"""Reproduce the two PS3 charts from validated runs, without timing estimates."""
import sys
import report
import spu
import hybrid
from attention_chart import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt


def archive(name):
    return report.read(BASE/name/"summary.json")


def finish(line,path):
    path.write_text("\n".join(line+["</g></svg>"])+"\n")


def bar(line,x,y,width,color):
    line.append(f'<rect x="{x}" y="{y-11}" width="{width:.2f}" height="22" rx="3" fill="{color}"/>')


def projection(batch,stream,reuse,path):
    for s,kind in zip((batch,stream,reuse),("tiles","mapped","reuse")):
        if s["mode"]!=kind or spu.analyze(s)!=s["stats"]:
            raise ValueError("unverified head")
    line,label,divider=canvas(902)
    label(36,43,"CELL.ACCELERATOR    /    SPU    /    A03-04 … A03-06",17,GREEN,True)
    label(1004,43,"PS3   ·   TinyStories 15M FP32",17,SOFT,end=True)
    label(36,94,"Классификатор на шести SPU",35,INK,True)
    label(36,135,"32 000 строк × 288 весов   ·   время одного вызова, мс   ·   меньше лучше",19,SOFT)
    divider(160)
    label(36,196,"A03-04    /    Блоков на команду",18,SOFT,True)
    label(437,196,"Команд",17,SOFT,True,True)
    label(1004,196,"Медиана",17,SOFT,True,True)
    for i,(name,count) in enumerate([("spu6","1  ·  A03-03"),("spu6b1","1"),("spu6b4","4"),
                                    ("spu6b16","16"),("spu6b64","64")]):
        y=231+i*38
        ms=batch["stats"][name]["ms"]["median"]
        k=next(r["commands"] for r in batch["samples"] if r["backend"]==name)
        label(36,y+7,count,19,INK)
        label(437,y+7,f"{k:,}".replace(","," "),19,INK,end=True)
        bar(line,474,y,ms*8,BLUE if i else SOFT)
        label(1004,y+7,fmt(ms),21,INK,True,True)
    divider(414)
    label(36,449,"A03-05C    /    Откуда SPU читают веса",18,SOFT,True)
    for i,(name,title,col) in enumerate([("spu6b64","Буферы, заполненные на PPE",BLUE),
                                        ("spu6m64","Прямой DMA из модели",GREEN),
                                        ("class8","Контроль PPE  ·  class8",GOLD)]):
        y=484+i*39
        ms=stream["stats"][name]["ms"]["median"]
        label(36,y+7,title,19,INK)
        bar(line,474,y,ms*8,col)
        label(1004,y+7,fmt(ms),21,INK,True,True)
    divider(595)
    label(36,633,"A03-06    /    Вектор x остаётся в Local Store до конца команды",18,SOFT,True)
    for i in range(6):
        x=38+164*i
        ms=reuse["stats"][f"spu{i+1}r64"]["ms"]["median"]
        h=3*ms
        line.append(f'<rect x="{x}" y="{797-h:.2f}" width="135" height="{h:.2f}" rx="3" fill="{BLUE}"/>')
        label(x,784-h,fmt(ms),21,INK,True)
        label(x,829,f"{i+1} SPU",18,SOFT)
    label(36,876,"Сравнения внутри серии. Подготовка контекстов и загрузка модели исключены.",18,SOFT)
    finish(line,path)


def generation(s,control,path):
    hybrid.validate(control)
    if s["checks"]!=control["checks"] or s["hashes"]!=control["hashes"]:
        raise ValueError("different builds")
    for k,v in s["series"].items():
        if len(v)!=5 or report.aggregate(v)!=s["stats"][k]:
            raise ValueError("unverified measurements")
    items=(("ref","PPE  ·  исходный",SOFT),("class8","PPE  ·  class8",GOLD),
           ("spu1","PPE + 1 SPU",BLUE),("spu6","PPE + 6 SPU",GREEN))
    def metric(name,key,mode="warm"):
        return s["stats"][f"PS3/{name}/{mode}"][key]
    line,label,divider=canvas(788)
    label(36,43,"CELL.ACCELERATOR    /    "+s["id"]+"    /    ГЕНЕРАЦИЯ",17,GREEN,True)
    label(1004,43,"PS3   ·   TinyStories 15M FP32",17,SOFT,end=True)
    label(36,94,"Генерация с классификатором на SPU",34,INK,True)
    label(36,133,"64 выходных токена   ·   прогретый кэш   ·   по пять запусков на консоли",19,SOFT)
    divider(160)
    label(36,198,"Скорость, токенов/с",18,SOFT,True)
    label(810,198,"Медиана",17,SOFT,True,True)
    label(1004,198,"Мин. – макс.",17,SOFT,True,True)
    scale=444/max(metric(k,"decode_tps")["max"] for k,_,_ in items)
    for i,(k,title,col) in enumerate(items):
        y=240+47*i
        v=metric(k,"decode_tps")
        label(36,y+7,title,20,INK,True)
        bar(line,248,y,scale*v["median"],col)
        label(810,y+7,fmt(v["median"]),22,INK,True,True)
        label(1004,y+7,fmt(v["min"])+"–"+fmt(v["max"]),18,SOFT,False,True)
    divider(420)
    label(36,461,"Медианы",18,SOFT,True)
    for x,title in [(453,"1-й токен, с"),(641,"Всё, с"),(815,"RSS, МиБ"),(1004,"К исходной")]:
        label(x,461,title,18,SOFT,True,True)
    for i,(k,title,col) in enumerate(items):
        y=505+39*i
        v=metric(k,"decode_tps")["median"]/metric("ref","decode_tps")["median"]
        label(36,y,title,19,col,True)
        for x,m in [(453,"ttft_s"),(641,"wall_s"),(815,"maxrss_kib")]:
            val=metric(k,m)["median"]
            label(x,y,fmt(val/1024,2) if m=="maxrss_kib" else fmt(val,3),20,INK,end=True)
        label(1004,y,fmt(v)+"×",20,col,True,True)
    divider(658)
    label(36,697,"На SPU вынесен весь выходной слой. Остальные слои работают на PPE.",18,SOFT)
    label(36,731,"Текст и 64 ID совпали. В проверке 256 позиций совпали все выбранные токены.",18,SOFT)
    label(36,763,"Отдельный прогон проверки чисел исключён из измерений скорости.",18,SOFT)
    finish(line,path)


if __name__=="__main__":
    projection(archive("A03-04"),archive("A03-05C"),archive("A03-06"),BASE/"spu-02.svg")
    if len(sys.argv)>1:
        generation(archive(sys.argv[1]),archive("A04-01"),BASE/sys.argv[1]/"generation.svg")
