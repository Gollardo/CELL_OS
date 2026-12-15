"""Plot measured paired times along with the independent label-order check."""
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import prefix_audit as qa
import audit


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    pairs=stats["paired"]
    line,label,divider=canvas(907)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-16",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Повторное использование начала запроса",33,INK,True)
    label(36,141,"8 разных запросов по 47 токенов   ·   5 парных повторов   ·   первый запрос всегда с нуля",18,SOFT)
    divider(170)
    label(36,219,"Время обработки всей очереди",23,INK,True)
    label(1004,219,fmt(pairs["speedup"]["median"],2)+"×",28,GREEN,True,True)
    label(36,263,"Режим",17,SOFT,True)
    label(351,263,"Медиана",17,SOFT,True)
    label(1004,263,"Мин…макс, с",17,SOFT,True,True)
    for i,(key,name) in enumerate((("cold_s","Весь ввод"),("warm_s","Общий префикс"))):
        y=310+66*i
        color=GREEN if i else BLUE
        g=pairs[key]
        t=g["median"]
        label(36,y+7,name,20,INK,True)
        line.append(f'<rect x="244" y="{y-11}" width="{368*t/pairs["cold_s"]["median"]:.2f}" height="22" rx="5" fill="{color}"/>')
        label(743,y+7,fmt(t,2)+" с",21,color,True,True)
        label(1004,y+7,fmt(g["min"],2)+"…"+fmt(g["max"],2),18,INK,True,True)
    reused=pairs["saved"]["median"]
    label(36,438,f"{reused:.0f} из 376 входных позиций уже вычислены. Число проходов по весам остаётся равным восьми.",18,SOFT)
    divider(469)
    label(36,516,"Контроль качества при перестановке A и B",23,INK,True)
    label(36,559,"Один и тот же фрагмент C появляется дважды. При перестановке выбор должен измениться.",18,SOFT)
    label(36,616,"Режим",17,SOFT,True)
    label(461,616,"Выбрано A",17,SOFT,True,True)
    label(710,616,"Верных ответов",17,SOFT,True,True)
    label(1004,616,"Верных пар",17,SOFT,True,True)
    for i,(key,name) in enumerate((("bf16","Эталон BF16"),("ps3","PS3 INT4"))):
        y=671+56*i
        row=stats[key]
        label(36,y,name,19,INK,True)
        for x,k,n in ((461,"a",8),(710,"correct",8),(1004,"both",4)):
            label(x,y,f"{row[k]} / {n}",21,BLUE if not i else GREEN,True,True)
    divider(775)
    label(36,822,"Модель выбрала A при обоих порядках. Ускорение не устраняет эту ошибку.",19,INK,True)
    label(36,866,"Контрольные пары сверены по всем логитам и выходам 24 слоёв. Время подготовки исключено.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-16"
    draw(audit.read(d/"summary.json"),d/"prefix.svg")
