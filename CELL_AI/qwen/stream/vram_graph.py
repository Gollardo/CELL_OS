"""Compare locality, requests and useful bytes at identical call counts."""
import audit
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import vram_audit as qa


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    line,label,divider=canvas(897)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q08-02",17,GREEN,True)
    label(1004,43,"RSX   ·   ps3vram   ·   Linux 6.18.67",17,SOFT,end=True)
    label(36,98,"Сколько стоит порядок чтения из VRAM",33,INK,True)
    label(36,141,"По 16 МиБ данных   ·   256 запросов по 64 КиБ   ·   5 повторов   ·   полная проверка каждого байта",18,SOFT)
    divider(170)
    modes=stats["modes"]
    for i,(k,title,units,cap) in enumerate((
            ("mib_s","Получено полезных данных за секунду","МиБ/с",200),
            ("fill_mib","Объём запросов на заполнение кэша драйвера","МиБ",70))):
        y=221+i*265
        label(36,y,title,23,INK,True)
        label(1004,y,"Медиана",17,SOFT,True,True)
        for j,(mode,name,color) in enumerate((
                ("linear","Подряд",GREEN),("strided","С шагом 256 КиБ",BLUE))):
            a=modes[mode][k]["median"]
            yy=y+62+57*j
            label(36,yy,name,19,INK,True)
            line.append(f'<rect x="254" y="{yy-18}" width="{526*a/cap:.1f}" height="22" rx="5" fill="{color}"/>')
            label(1004,yy,fmt(a,2)+" "+units,21,color,True,True)
        if i==0:
            label(36,y+177,"Одинаковый объём подкачки. Последовательное чтение в "+
                  fmt(stats["striped_vs_linear"]["median"])+" раза быстрее по медиане пар.",18,SOFT)
        else:
            label(36,y+177,"66 и 261 промах. Каждый промах запрашивает блок 256 КиБ, даже если нужна только часть.",18,SOFT)
        divider(y+211)
    label(36,749,"Отдельный контроль в порядке адресов",21,INK,True)
    for x,mode,name in ((36,"touch","Касание страниц"),(512,"populate","Предзагрузка по 1 МиБ")):
        label(x,792,name,17,SOFT)
        label(x,837,fmt(modes[mode]["mib_s"]["median"])+" МиБ/с",23,INK,True)
    label(36,874,"Тест подкачки Linux без нейросети. Объём запросов рассчитан по промахам, скорость шины не измерялась.",16,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q08-02"
    draw(audit.read(d/"summary.json"),d/"vram.svg")
