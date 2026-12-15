"""Generate Q07-05 timing and memory comparison from verified PS3 events."""
from graph import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt, finish, bar
import prefetch_audit as pa
import audit


def draw(data,dest):
    stats=pa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    ordered=["0",*sorted((m for m in stats if m not in ("0","all")),key=int),"all"]
    top=min(stats,key=lambda k:stats[k]["fixed_s"])
    h=562+len(stats)*104
    line,label,divider=canvas(h)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-05",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,97,"Предзагрузка страниц при вытеснении 192 МиБ",33,INK,True)
    label(36,139,"По одному процессу на режим  ·  пять повторов одной позиции  ·  меньше секунд — быстрее",18,SOFT)
    divider(165)
    label(36,202,"Лимит на тензор",17,SOFT,True)
    label(308,202,"Время шага, с",17,SOFT,True)
    label(793,202,"Медиана",17,SOFT,True,True)
    label(1004,202,"Мин. … макс.",17,SOFT,True,True)
    def name(m):
        return {"0":"Без предзагрузки","all":"Весь тензор","384":"384 страницы"}.get(m,m+" страниц")
    for j,m in enumerate(ordered):
        y=248+j*52
        r=stats[m]
        selected=m==top
        c=GREEN if selected else BLUE
        label(36,y+6,name(m),19,c if selected else INK,selected)
        bar(line,308,y,399*r["fixed_s"]/max(v["fixed_s"] for v in stats.values()),c)
        label(793,y+6,fmt(r["fixed_s"],3),20,INK,True,True)
        label(1004,y+6,fmt(r["min_s"],3)+" … "+fmt(r["max_s"],3),18,SOFT,False,True)
    start=y+49
    divider(start)
    label(36,start+43,"Доступная память в течение сеанса",24,INK,True)
    label(36,start+77,"Показан минимум MemAvailable. Вертикальная черта — порог остановки 32 МиБ.",18,SOFT)
    x0=308
    scale=415/max(70,max(x["min_available_kib"]/1024 for x in stats.values()))
    label(36,start+121,"Лимит на тензор",17,SOFT,True)
    label(x0,start+121,"Минимум, МиБ",17,SOFT,True)
    label(1004,start+121,"Запас, МиБ",17,SOFT,True,True)
    for j,m in enumerate(ordered):
        y=start+163+j*52
        mem=stats[m]["min_available_kib"]/1024
        label(36,y+6,name(m),19,INK)
        bar(line,x0,y,mem*scale,BLUE if m!=top else GREEN)
        label(795,y+6,fmt(mem,1),20,INK,True,True)
        label(1004,y+6,"+"+fmt(mem-32,1),20,INK,True,True)
    x=x0+32*scale
    line.append(f'<path d="M{x:.2f} {start+142} V{y+22}" stroke="{GOLD}" stroke-width="3"/>')
    divider(y+49)
    label(36,y+88,"Обычная генерация   ·   ответ 1024 и EOS",21,INK,True)
    for j,m in enumerate(ordered):
        pos=36+970*j/len(ordered)
        label(pos,y+125,name(m),16,SOFT)
        label(pos,y+163,fmt(stats[m]["answer_s"])+" с",26,GREEN if m==top else INK,True)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-05"
    draw(audit.read(d/"summary.json"),d/"prefetch.svg")
