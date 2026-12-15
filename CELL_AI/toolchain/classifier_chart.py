"""Plot measured paired effects for PPE classification. Never mix builds."""
from attention_chart import BASE, GREEN, GOLD, SOFT, INK, canvas, fmt
import math
import report
import sys


def render(short, full, path):
    for key in ("build", "roles", "trace256", "inputs"):
        if short[key] != full[key]:
            raise ValueError(f"mismatched {key}")
    if set(short["traces"].values()) != {short["trace256"]}:
        raise ValueError("unverified trace")
    versions = ["scores", "class8"]
    if [short["roles"][k] for k in ("stable", "candidate")] != versions:
        raise ValueError("unexpected roles")
    rows = []
    for mode, title in (("cold","Холодный старт"),("warm","Прогретый кэш")):
        runs = [short["stats"][f"PS3/{v}/{mode}"]["decode_tps"] for v in versions]
        pairs = short["comparison"][f"PS3/class8/{mode}"]["paired_to_stable"]["ratios"]
        rows.append((title, runs, pairs))
    for i in range(1,6):
        key = f"window_{i}" if i<=4 else "positions_s"
        title = f"{(i-1)*64}–{64*i-1}" if i<=4 else "Все 256 позиций"
        runs = [full["stats"][v][key] for v in versions]
        rows.append((title, runs, full["comparison"]["scores"][key]["paired_ratios"]))
    line,label,divider = canvas(716)
    label(36,43,"CELL.ACCELERATOR    /    PPE    /    "+short["id"]+"  +  "+full["id"],17,GREEN,True)
    label(1004,43,"PS3   ·   TinyStories 15M FP32",17,SOFT,end=True)
    label(36,97,"Классификатор на AltiVec",36,INK,True)
    label(36,135,"Считаем по 4 или 8 выходных строк за раз. Остальные слои работают одинаково.",20,SOFT)
    divider(162)
    bound = max(1,math.ceil(max(abs(100*(p-1)) for _,_,pairs in rows for p in pairs)))
    zero = 700
    scale = 158/bound
    for x,title in [(340,"4 строки"),(469,"8 строк"),(1004,"Изменение")]:
        label(x,197,title,18,SOFT,True,True)
    for x,title in [(542,f"−{bound}%"),(zero,"0"),(858,f"+{bound}%")]:
        label(x+12,197,title,16,SOFT,end=True)
    for x in [zero-158,zero,zero+158]:
        color = "#7b98a3" if x==zero else "#29414b"
        line.append(f'<path d="M{x} 210v386" stroke="{color}" stroke-width="1.5"/>')
    label(36,197,"Генерация, токенов/с",18,SOFT,True)
    label(36,343,"Контекст, позиций/с",18,SOFT,True)
    for i,(title,(a,b),pairs) in enumerate(rows):
        if len(pairs)!=5 or a["n"]!=5 or b["n"]!=5:
            raise ValueError("incomplete sample")
        y = 235+47*i+(50 if i>=2 else 0)
        value = 100*(b["median"]/a["median"]-1)
        color = GREEN if value>0 else GOLD
        label(36,y+7,title,20,INK,i in (1,6))
        for x,v in [(340,a),(469,b)]:
            label(x,y+7,fmt(v["median"]),21,INK,i in (1,6),True)
        for j,p in enumerate(pairs):
            px = zero+scale*100*(p-1)
            line.append(f'<circle cx="{px}" cy="{y+(j-2)*6}" r="3" fill="{SOFT}"/>')
        x = zero+scale*value
        line.append(f'<path d="M{x} {y-9}l8 9 -8 9 -8 -9z" fill="{color}" stroke="#10212a"/>')
        label(1004,y+7,("+" if value>0 else "")+fmt(value)+"%",21,color,True,True)
    divider(618)
    label(36,655,"Точки показывают разницу в каждом из пяти раундов. Ромб показывает отношение медиан.",18,SOFT)
    label(36,687,"Слева от нуля быстрее 4 строки, справа быстрее 8. Каждая пара измерена на самой PS3.",18,SOFT)
    path.write_text("\n".join(line+["</g></svg>"])+"\n")


if __name__=="__main__":
    first,second = [BASE/name for name in sys.argv[1:]]
    render(report.read(first/"summary.json"), report.read(second/"summary.json"),
           first/"classifier.svg")
