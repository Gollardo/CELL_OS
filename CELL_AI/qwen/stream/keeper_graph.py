"""Show the repeated-page probe and measured Qwen time saved."""
from graph import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt, finish, bar
import keeper_audit as qa
import packed_audit
import audit


def draw(data,dest):
    old=audit.read(BASE/"Q07-08/summary.json")
    stats=qa.analyze(data)
    if stats!=data["summary"] or packed_audit.analyze(old)!=old["summary"]:
        raise ValueError("unverified measurements")
    items=(("Q07-08B",old["summary"]["decode"]["all"],old["runs"]["decode"]["all"]),
           ("Q07-09",stats["decode"],data["runs"]["decode"]))
    line,label,divider=canvas(1012)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-09",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Повторное использование весов в VRAM",34,INK,True)
    label(36,140,"Те же шесть SPU  ·  192 МиБ  ·  без предзагрузки  ·  пять повторов второй позиции",18,SOFT)
    divider(165)
    label(36,211,"Из чего складывается время шага",26,INK,True)
    label(1004,211,"Медианный шаг, с",17,SOFT,end=True)
    parts=(("Копия и подкачка",BLUE),("Вытеснение",GOLD),("Матрицы",GREEN),("Прочее",SOFT))
    base=items[0][1]["timers"]["seconds"]["median"]
    for i,(name,s,r) in enumerate(items):
        y=271+i*63
        row=sorted((x for x in r["events"] if x.get("step")==1),key=lambda x:x["seconds"])[2]
        durations=[row["unpack"],row["pageout"],row["body"]+row["head"]]
        durations.append(row["seconds"]-sum(durations))
        x=183
        label(36,y+6,name,20,INK,True)
        for t,(_,color) in zip(durations,parts):
            w=633*t/base
            line.append(f'<rect x="{x:.2f}" y="{y-15}" width="{w:.2f}" height="31" fill="{color}"/>')
            x+=w
        label(1004,y+7,fmt(row["seconds"],3),24,GREEN if i else INK,True,True)
    for (name,c),x in zip(parts,(183,425,641,843)):
        label(x,399,name,18,c,True)
    divider(432)
    label(36,480,"Сколько страниц записано повторно",26,INK,True)
    label(36,519,"Образец 8 МиБ  ·  2048 страниц  ·  медиана 15 проходов  ·  разное заполнение подкачки",17,SOFT)
    label(36,565,"Фон пробы, МиБ",17,SOFT,True)
    for j,key in enumerate(("0","160","164","176")):
        x=397+200*j
        label(x,565,key,19,SOFT,True,True)
        for i,k in enumerate(("0","1")):
            t=data["probe"]["summary"][key][k]["swapout"]
            label(x,614+45*i,str(t),22,GREEN if i else GOLD if t else INK,True,True)
    label(36,614,"Обычно",19,INK,True)
    label(36,659,"Вторая ссылка",19,GREEN,True)
    divider(695)
    label(36,743,"Измерения на полной модели",26,INK,True)
    labels=("Ток/с","Первый токен","Ответ 1024","Запись за шаг")
    for x,h in zip((393,585,788,1004),labels):
        label(x,795,h,17,SOFT,True,True)
    for i,(name,s,r) in enumerate(items):
        y=847+i*48
        c=GREEN if i else INK
        label(36,y,name,20,c,True)
        swaps=sorted(x["swapout"] for x in r["events"] if x.get("step")==1)
        values=(fmt(s["decode_tps"],3),fmt(s["ttft_s"])+" с",fmt(s["answer_s"])+" с",
                fmt(swaps[2]/256,0)+" МиБ")
        for x,t in zip((393,585,788,1004),values):
            label(x,y,t,22,c,True,True)
    label(36,954,"Запись за шаг измерена по pswpout. На PS3 задействована видеопамять, zram пуста.",17,SOFT)
    label(36,982,"Первичная доставка весов по сети не входит в эти интервалы.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-09"
    draw(audit.read(d/"summary.json"),d/"keeper.svg")
