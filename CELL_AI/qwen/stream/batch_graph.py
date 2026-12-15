"""Show both total decode throughput and latency for real queues."""
import audit
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import batch_audit as qa


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    widths=stats["widths"]
    pairs=stats["paired"]
    line,label,divider=canvas(996)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-15",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Четыре задачи за один проход по весам",34,INK,True)
    label(36,141,"18 входных токенов на запрос   ·   5 повторов   ·   все шесть SPU",19,SOFT)
    divider(169)
    label(36,214,"Задач",17,SOFT,True)
    label(151,214,"Суммарно, ток/с",17,SOFT,True)
    label(664,214,"Масштаб",17,SOFT,True,True)
    label(838,214,"1-й шаг, с",17,SOFT,True,True)
    label(1004,214,"2-й шаг, с",17,SOFT,True,True)
    peak=max(g["decode_tps"]["median"] for g in widths.values())
    for i,(name,g) in enumerate(widths.items()):
        y=261+59*i
        color=GREEN if name=="4" else BLUE
        tps=g["decode_tps"]["median"]
        label(36,y+7,name,20,INK,True)
        line.append(f'<rect x="151" y="{y-11}" width="{303*tps/peak:.2f}" height="22" rx="5" fill="{color}"/>')
        label(541,y+7,fmt(tps,3),19,color,True,True)
        label(664,y+7,fmt(g["scale"],2)+"×",19,INK,True,True)
        label(838,y+7,fmt(g["ttft_s"]["median"],3),19,INK,True,True)
        label(1004,y+7,fmt(g["decode_s"]["median"],3),19,INK,True,True)
    label(36,494,"Первый шаг обрабатывает все входы. Второй выдаёт по одному токену на задачу.",18,SOFT)
    divider(525)
    label(36,575,"Очередь из четырёх разных запросов",24,INK,True)
    label(1004,575,fmt(pairs["speedup"]["median"],2)+"×",28,GREEN,True,True)
    label(36,616,"5 парных сравнений   ·   12 выходных позиций   ·   выше скорость всей очереди",17,SOFT)
    label(36,668,"Режим",17,SOFT,True)
    label(447,668,"Проходов",17,SOFT,True,True)
    label(737,668,"Чтение подкачки, МиБ",17,SOFT,True,True)
    label(1004,668,"Расчёт, с",17,SOFT,True,True)
    for i,(key,name,count) in enumerate((("serial","По одному",12),("batch","Пакет из четырёх",5))):
        y=725+54*i
        color=GREEN if i else BLUE
        label(36,y,name,20,color,True)
        label(447,y,str(count),20,INK,True,True)
        label(737,y,fmt(pairs[key+"_mib"]["median"],1),20,INK,True,True)
        label(1004,y,fmt(pairs[key+"_s"]["median"],2),20,color,True,True)
    divider(818)
    label(36,865,"Время до первого токена в очереди",20,INK,True)
    label(1004,865,fmt(pairs["serial_first_s"]["median"])+" с → "+fmt(pairs["batch_first_s"]["median"])+" с",23,BLUE,True,True)
    label(36,911,"Медианы вычислений без загрузки и передачи трасс. Ответы всей группы возвращаются вместе.",17,SOFT)
    label(36,949,"Точность сохранилась. В обоих режимах верны две задачи из четырёх.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-15"
    draw(audit.read(d/"summary.json"),d/"batch.svg")
