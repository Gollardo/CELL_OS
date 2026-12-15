"""Plot three nested disk intervals separately from RAM-backed swap."""
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import meter_audit as qa
import audit


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    line,label,divider=canvas(835)
    def total(k):
        return sum(item[k] for item in stats.values())
    def digits(n):
        return f"{n:,}".replace(","," ")
    items=(("4 задачи","live"),("5 ответов","decode"),("5 длин входа","sweep"))
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-14",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,100,"Что именно читает консоль",36,INK,True)
    label(36,145,"30 шагов генерации и обработки входа   ·   3 запуска по локальной сети",19,SOFT)
    divider(175)
    for x,k,title in ((36,"task_read","Процесс, МиБ"),(390,"swap_read","Подкачка, МиБ"),(756,"engine_read","HDD в движке, КиБ")):
        label(x,220,title,18,SOFT,True)
        label(x,273,fmt(total(k)/(1024 if k=="engine_read" else 1048576),2),36,GREEN,True)
    label(36,322,"Чтение процесса совпало с объёмом подкачки. Эти значения нельзя складывать.",19,INK)
    divider(352)
    label(36,399,"Чтение всего диска за разные интервалы",23,INK,True)
    label(1004,399,"КиБ",18,SOFT,True,True)
    label(36,442,"Серия",17,SOFT,True)
    label(429,442,"Движок",17,SOFT,True,True)
    label(639,442,"Оболочка",17,SOFT,True,True)
    label(1004,442,"Вместе с SSH",17,SOFT,True,True)
    scale=max(r["outer_read"] for r in stats.values()) or 1
    for i,(name,key) in enumerate(items):
        y=493+54*i
        r=stats[key]
        label(36,y,name,19,INK,True)
        for x,k,col in ((429,"engine_read",GREEN),(639,"release_read",BLUE),(1004,"outer_read",INK)):
            label(x,y,digits(r[k]//1024),20,col,True,True)
        line.append(f'<rect x="675" y="{y-13}" width="{205*r["outer_read"]/scale:.2f}" height="10" rx="5" fill="{BLUE}"/>')
    divider(639)
    label(36,684,"Суммарно за три внешних интервала",20,INK,True)
    label(1004,684,digits(total("outer_read")//1024)+" КиБ чтения",23,GREEN,True,True)
    label(36,729,"Каждый следующий интервал включает предыдущий. Учтены и фоновые процессы ОС.",18,SOFT)
    label(36,772,"Веса переданы по LAN. Подкачка размещена в видеопамяти, zram осталась пустой.",18,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-14"
    draw(audit.read(d/"summary.json"),d/"meter.svg")
