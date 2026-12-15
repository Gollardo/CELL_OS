"""Reproduce the phase 02 attention profile from measured context reports."""
from html import escape
from pathlib import Path
import report

BASE=Path(__file__).resolve().parents[1]/"benchmarks/accelerator"
INK="#f4f8fb"
SOFT="#afc7d0"
GREEN="#67e0c3"
GOLD="#ffcf83"
BLUE="#7fb6e3"


def fmt(value,n=2):
    return f"{value:.{n}f}".replace(".",",")


def canvas(height):
    line=[f'<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="{height}" viewBox="0 0 1040 {height}">',
          '<rect width="100%" height="100%" rx="16" fill="#10212a"/>',
          '<g font-family="Arial,sans-serif">']
    def label(x,y,s,size=18,color=INK,bold=False,end=False):
        weight=700 if bold else 400
        align="end" if end else "start"
        line.append(f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" '
                    f'font-weight="{weight}" fill="{color}">{escape(s)}</text>')
    def divider(y):
        line.append(f'<path d="M36 {y}h968" stroke="#34505b"/>')
    return line,label,divider


def draw(profile,output):
    segments=profile["profile"]["windows"]
    if len(segments)!=4 or profile["traces"]["stages"]!=profile["trace256"]:
        raise ValueError("unverified profile")
    def med(w,k):
        if w[k]["n"]!=5:
            raise ValueError("missing samples")
        return w[k]["median"]
    line,label,divider=canvas(684)
    label(36,41,"CELL.ACCELERATOR    /    PPE    /    "+profile["id"],17,GREEN,True)
    label(1004,41,"PS3   ·   TinyStories 15M FP32   ·   AltiVec",17,SOFT,end=True)
    label(36,93,"Сколько времени занимает внимание",34,INK,True)
    label(36,130,"Время на позицию в четырёх окнах контекста, мс   ·   медианы пяти проходов",19,SOFT)
    parts=[("scores","Оценки Q × K",GREEN),("softmax","Softmax",GOLD),("values","Сумма по V",BLUE)]
    for (name,title,color),left in zip(parts,[37,283,498]):
        line.append(f'<rect x="{left}" y="161" width="16" height="16" rx="3" fill="{color}"/>')
        label(left+27,176,title,18,INK,True)
    label(1004,176,"Всего на внимание",17,SOFT,end=True)
    # Stack the three medians. The independent total is printed separately.
    max_ms=max(sum(med(w,key) for key,_,_ in parts) for w in segments)
    scale=684/max_ms
    for i,w in enumerate(segments):
        y=219+i*55
        label(36,y+6,f"{64*i}–{64*i+63}",19,SOFT)
        x=157
        line.append(f'<rect x="157" y="{y-15}" width="684" height="30" fill="#203843"/>')
        for k,_,color in parts:
            width=med(w,k)*scale
            line.append(f'<rect x="{x}" y="{y-15}" width="{width}" height="30" fill="{color}"/>')
            x+=width
        label(1004,y+7,fmt(med(w,"attention"))+" мс",21,INK,True,True)
    divider(429)
    label(36,467,"Часть вычисления",17,SOFT)
    for x,title in zip([540,765,1004],["0–63","192–255","Разница"]):
        label(x,467,title,17,SOFT,end=True)
    for j,(k,title,color) in enumerate(parts+[("gemv","Матрицы модели",INK)]):
        y=505+j*35
        a,b=med(segments[0],k),med(segments[-1],k)
        label(36,y,title,19,color,True)
        label(540,y,fmt(a,3),19,INK,end=True)
        label(765,y,fmt(b,3),19,INK,end=True)
        label(1004,y,("+" if b>=a else "")+fmt(b-a,3),19,color,True,True)
    divider(632)
    label(36,661,"Итог по вниманию измерен в каждом проходе. Медиана суммы может отличаться от суммы медиан.",16,SOFT)
    output.write_text("\n".join(line+["</g></svg>\n"]))


def acceleration(short, pairs, output):
    """Report each improvement against the stable implementation in that run."""
    if len(pairs)!=2 or short["roles"]!=pairs[-1][0]["roles"]:
        raise ValueError("wrong control or number of context runs")
    if set(short["traces"].values())!={short["trace256"]}:
        raise ValueError("unverified decode")
    for data,_ in pairs:
        if data["inputs"]!=short["inputs"] or data["trace256"]!=short["trace256"]:
            raise ValueError("different model or trace")
        for runs in data["series"].values():
            if len(runs)!=5 or any(row["checks"]!=data["reference_checks"] for row in runs):
                raise ValueError("incomplete replay")
    key="PS3/"+short["roles"]["candidate"]+"/warm"
    stats=short["stats"][key]
    gain=short["comparison"][key]["median_ratio"]
    line,label,divider=canvas(739)
    label(36,41,"CELL.ACCELERATOR    /    PPE    /    02",17,GREEN,True)
    label(1004,41,"PS3   ·   TinyStories 15M FP32   ·   14.12.2026",17,SOFT,end=True)
    label(36,92,"Генерация с оптимизированным вниманием",33,INK,True)
    label(1004,89,short["id"],19,GREEN,True,True)
    for x,num,description in (
        (36,fmt(stats["decode_tps"]["median"]),"токена/с"),
        (280,fmt(gain)+"×","к исходной версии"),
        (525,fmt(stats["ttft_s"]["median"],3)+" с","до первого токена"),
        (778,fmt(stats["maxrss_kib"]["median"]/1024)+" МиБ","пиковый RSS")):
        label(x,152,num,37,GREEN,True)
        label(x,182,description,18,SOFT)
    label(36,220,"Прогретый файловый кэш   ·   5 входных и 64 выходных токена   ·   медиана пяти запусков",17,SOFT)
    divider(246)
    label(36,292,"Скорость по мере заполнения контекста",26,INK,True)
    label(36,324,"Отдельный тест на 256 позициях   ·   только forward, позиций/с   ·   по пять проходов",17,SOFT)
    high=max(1,*(abs(100*(a["median_ratio"]-1)) for data,_ in pairs
                 for a in data["comparison"][data["roles"]["stable"]].values()))
    for index,(data,title) in enumerate(pairs):
        x=36+index*500
        stable=data["roles"]["stable"]
        candidate=data["roles"]["candidate"]
        label(x,373,title,21,INK,True)
        label(x,404,"Позиции",16,SOFT)
        label(x+162,404,stable,16,SOFT,True,True)
        label(x+250,404,candidate,16,GREEN,True,True)
        label(x+458,404,"Прирост",16,SOFT,False,True)
        for i,k in enumerate(["window_1","window_2","window_3","window_4","positions_s"]):
            y=447+i*44+(10 if i==4 else 0)
            a,b=[data["stats"][v][k]["median"] for v in (stable,candidate)]
            rate=100*(b/a-1)
            label(x,y,("0–255" if i==4 else f"{64*i}–{64*i+63}"),18,INK if i==4 else SOFT,i==4)
            label(x+162,y,fmt(a),19,INK,i==4,True)
            label(x+250,y,fmt(b),19,GREEN,True,True)
            color=GOLD if rate<0 else GREEN
            width=106*abs(rate)/high
            line.append(f'<rect x="{x+265}" y="{y-13}" width="{width:.2f}" height="12" rx="3" fill="{color}"/>')
            label(x+458,y,("+" if rate>=0 else "")+fmt(rate,1)+"%",18,color,True,True)
    divider(598)
    divider(664)
    label(36,705,"В каждой серии прирост рассчитан к своему контролю. Строка 0–255 показывает весь проход.",17,SOFT)
    output.write_text("\n".join(line+["</g></svg>\n"]))


if __name__=="__main__":
    root=BASE/"A02-08B"
    draw(report.read(root/"summary.json"),root/"attention.svg")
    acceleration(report.read(BASE/"A02-10"/"summary.json"),
                 [(report.read(BASE/"A02-09L"/"summary.json"),"A02-09   ·   Сумма по V"),
                  (report.read(BASE/"A02-10LB"/"summary.json"),"A02-10   ·   Оценки Q × K")],
                 BASE/"ppe-attention.svg")
