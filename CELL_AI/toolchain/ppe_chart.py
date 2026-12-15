"""Regenerate the second PPE research report from the archived PS3 runs."""
from html import escape
from pathlib import Path
import report

ROOT=Path(__file__).resolve().parents[1]/"benchmarks/accelerator"
# Decisions reflect the engineering log, not an automatic significance test.
RUNS=[("A02-04","Объединение Q, K и V",True),
      ("A02-05","AltiVec",True),
      ("A02-06","Предвыборка весов",False)]
INK="#f4f8fb"
SOFT="#afc7d0"
GREEN="#67e0c3"
GOLD="#ffcf83"


def fmt(value,n=2):
    return f"{value:.{n}f}".replace(".",",")


def draw(root,output):
    data=[report.read(root/name/"summary.json") for name,_,_ in RUNS]
    accepted=[d for d,(_,_,ok) in zip(data,RUNS) if ok][-1]
    key="PS3/"+accepted["roles"]["candidate"]+"/warm"
    best=accepted["stats"][key]
    gain=accepted["comparison"][key]["median_ratio"]
    line=['<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="732" viewBox="0 0 1040 732">',
          '<rect width="100%" height="100%" rx="16" fill="#10212a"/>',
          '<g font-family="Arial,sans-serif">']
    def label(x,y,s,size=18,color=INK,bold=False,end=False):
        weight=700 if bold else 400
        align="end" if end else "start"
        line.append(f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" '
                    f'font-weight="{weight}" fill="{color}">{escape(s)}</text>')
    def divider(y):
        line.append(f'<path d="M36 {y}h968" stroke="#34505b"/>')
    label(36,41,"CELL.ACCELERATOR    /    PPE    /    02",17,GREEN,True)
    label(1004,41,"PS3   ·   TinyStories 15M FP32   ·   14.12.2026",17,SOFT,end=True)
    label(36,91,"Генерация на двух потоках PPE",34,INK,True)
    label(1004,90,accepted["id"]+"   /   "+accepted["roles"]["candidate"],20,GREEN,True,True)
    for x,num,description in (
        (36,fmt(best["decode_tps"]["median"]),"токена/с"),
        (278,fmt(gain)+"×","к исходной версии"),
        (526,fmt(best["ttft_s"]["median"],3)+" с","до первого токена"),
        (778,fmt(best["maxrss_kib"]["median"]/1024)+" МиБ","пиковый RSS")):
        label(x,152,num,37,GREEN,True)
        label(x,181,description,18,SOFT)
    divider(205)
    label(36,239,"Сравнение в каждой серии",21,INK,True)
    label(1004,239,"Медиана и диапазон за пять запусков  ·  токенов/с",17,SOFT,end=True)
    scale=335/max(d["stats"][name]["decode_tps"]["max"] for d in data
                  for name in d["stats"] if name.endswith("/warm"))
    for i,((eid,desc,ok),d) in enumerate(zip(RUNS,data)):
        if d["id"]!=eid or set(d["traces"].values())!={d["trace256"]}:
            raise ValueError(eid)
        y=280+i*129
        ink=GREEN if ok else GOLD
        current="PS3/"+d["roles"]["candidate"]+"/warm"
        ratio=d["comparison"][current]["ratio_to_stable"]
        label(36,y,eid,17,SOFT,True)
        label(138,y,desc,20,INK,True)
        text=("+" if ratio>=1 else "")+fmt(100*(ratio-1),3 if abs(1-ratio)<0.001 else 2)+"%    ·    "
        label(1004,y,text+("принято" if ok else "в пределах разброса"),18,ink,True,True)
        for j,role in enumerate(("stable","candidate")):
            name=d["roles"][role]
            s=d["stats"]["PS3/"+name+"/warm"]["decode_tps"]
            if s["n"]!=5: raise ValueError("incomplete observations")
            yy=y+36+j*33
            color=ink if j else SOFT
            label(36,yy,"Кандидат" if j else "Контроль",17,SOFT)
            label(160,yy,name,18,color,True)
            w=s["median"]*scale
            lo,hi=s["min"]*scale,s["max"]*scale
            line.append(f'<rect x="299" y="{yy-13}" width="{w:.3f}" height="13" rx="3" fill="{color}"/>')
            line.append(f'<path d="M{299+lo} {yy-18}v23m0 -11.5h{hi-lo}m0 -11.5v23" stroke="white" fill="none" stroke-width="2"/>')
            label(755,yy,fmt(s["median"],3),20,color,True,True)
            label(1004,yy,fmt(s["min"],3)+"  —  "+fmt(s["max"],3),18,SOFT,end=True)
        divider(y+95)
    label(36,671,"Прогретый файловый кэш   ·   5 входных и 64 выходных токена   ·   seed 42",17,SOFT)
    baseline=accepted["stats"]["PS3/ref/warm"]["decode_tps"]["median"]
    label(36,703,"Исходный PPE в "+accepted["id"]+" показал "+fmt(baseline,3)+" токена/с.  Каждый прирост рассчитан к контролю своей серии.",17,SOFT)
    output.write_text("\n".join(line+["</g></svg>\n"]))


if __name__=="__main__":
    draw(ROOT,ROOT/"ppe-02.svg")
