"""Show what the observed Linux/RSX path does during actual Qwen inference."""
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import rsx_audit as qa
import audit


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    line,label,divider=canvas(969)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q08-01",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Что уже делает RSX при генерации",34,INK,True)
    label(36,141,"Второй токен   ·   вход из 18 токенов   ·   5 повторов   ·   одинаковые логиты и состояния слоёв",18,SOFT)
    divider(170)
    label(36,220,"Видеопамять и копирование через DMA",22,INK,True)
    c=stats["decode"]["cache"]
    for i,(name,key,color) in enumerate((
            ("Подкачка Linux","swapin_mib",BLUE),("Запросы к VRAM","requested_mib",GREEN))):
        y=283+i*63
        t=c[key]["median"]
        label(36,y,name,19,INK,True)
        line.append(f'<rect x="248" y="{y-16}" width="{534*t/210:.1f}" height="22" rx="4" fill="{color}"/>')
        label(1004,y,fmt(t)+" МиБ",21,color,True,True)
    label(36,403,"Две оценки одного обмена. Складывать их нельзя. Объём запросов равен 812 промахам по 256 КиБ.",17,SOFT)
    divider(439)
    label(36,486,"Как предзагрузка меняет время одного шага",23,INK,True)
    for x,name in ((36,"Режим"),(491,"Запросы к VRAM"),(745,"Время"),(1004,"Токенов/с")):
        label(x,543,name,17,SOFT,True,x>36)
    for i,(key,name) in enumerate((("control","Без предзагрузки"),("decode","С предзагрузкой"))):
        s=stats[key]
        y=601+i*54
        color=GREEN if i else BLUE
        label(36,y,name,20,INK,True)
        label(491,y,fmt(s["cache"]["requested_mib"]["median"])+" МиБ",20,INK,True,True)
        label(745,y,fmt(s["timers"]["seconds"]["median"],3)+" с",20,color,True,True)
        label(1004,y,fmt(s["decode_tps"],3),20,color,True,True)
    divider(704)
    label(36,757,"Умножение для словаря занимает "+fmt(100*c["head_fraction"]["median"])+"% времени",23,INK,True)
    label(36,801,"Если убрать только умножение для словаря, сохранив все остальные затраты,",19,SOFT)
    label(36,837,"расчётный предел ускорения этой позиции составит "+fmt(c["head_only_limit"]["median"],3)+"×.",19,SOFT)
    label(36,888,"Больше можно выиграть, если сократить сам обмен весами.",20,GREEN,True)
    label(36,936,"Шесть SPU вычисляют матрицы. Шейдеры RSX в опыте не запускались. Загрузка весов исключена.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q08-01"
    draw(audit.read(d/"summary.json"),d/"rsx.svg")
