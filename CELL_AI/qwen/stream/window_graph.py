"""Reproduce the chart strictly from the archived PS3 runs."""
from graph import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt, finish
import window_audit as wa
import audit


def draw(data,dest):
    replay=data["replay"]
    if wa.summary(replay["events"])!=replay["summary"]:
        raise ValueError("unverified timings")
    live=data["live"]
    if audit.metrics(wa.verify(live["events"]))!=live["metrics"]:
        raise ValueError("invalid generation")
    rows=wa.verify(replay["events"])[1:]
    line,label,divider=canvas(838)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-04",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,95,"Время шага и запас оперативной памяти",34,INK,True)
    label(36,137,"Одна позиция ответа   ·   по пять повторов на режим   ·   показан проход с медианным временем",18,SOFT)
    colors=[BLUE,GOLD,GREEN,"#788fa6"]
    for x,c,name in zip([36,266,503,755],colors,["Распаковка","Вытеснение","Ожидание ввода","Прочее"]):
        line.append(f'<rect x="{x}" y="161" width="16" height="16" rx="3" fill="{c}"/>')
        label(x+26,175,name,17)
    divider(200)
    label(36,237,"Вытеснение за шаг",17,SOFT,True)
    label(805,237,"Шаг, с",17,SOFT,True,True)
    label(1004,237,"Мин. RAM, МиБ",17,SOFT,True,True)
    for i,m in enumerate(wa.MODES):
        stats=replay["summary"][m]
        row=sorted((r for r in rows if wa.mode(r)==m),key=lambda r:r["seconds"])[2]
        sec=stats["median"]
        values=[row[k] for k in ("unpack","pageout","io")]
        values.append(sec-sum(values))
        y=277+i*53
        name=m[:3]+" МиБ"+(" + предзагрузка" if row["ahead"] else "")
        active=m==live["events"][0]["window"]
        label(36,y+7,name,18,GREEN if active else INK,active)
        x=299
        for c,v in zip(colors,values):
            width=v*80
            line.append(f'<rect x="{x:.2f}" y="{y-12}" width="{width:.2f}" height="24" fill="{c}"/>')
            x+=width
        label(805,y+7,fmt(sec,3),20,INK,True,True)
        label(1004,y+7,fmt(stats["available_kib"]/1024,1),20,INK,True,True)
    divider(480)
    label(36,521,"Отдельный сеанс   ·   ответы самой PS3",24,INK,True)
    label(36,559,"Задание",17,SOFT,True)
    for x,s in [(520,"Ожидалось"),(795,"Получено"),(1004,"Время, с")]:
        label(x,559,s,17,SOFT,True,True)
    for i,(name,t) in enumerate(zip(["Python   ·   2 ** 10","Извлечь значение RSX","C   ·   a > b ? a : b","Классифицировать OOM"],live["tasks"])):
        y=601+i*44
        label(36,y,name,19)
        label(520,y,t["expected"],19,INK,False,True)
        label(795,y,t["text"]+("" if t["eos"] else "…"),19,GREEN if t["exact"] else GOLD,True,True)
        label(1004,y,fmt(t["seconds"]),19,INK,False,True)
    divider(762)
    label(36,802,"Время задания включает первый токен. Многоточие означает остановку по лимиту ответа.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-04"
    draw(audit.read(d/"summary.json"),d/"window.svg")
