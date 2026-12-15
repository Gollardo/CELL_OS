"""Plot measured latencies with identical resident policy for Q07-08."""
from graph import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt, finish, bar
import packed_audit as qa
import audit


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    rows=[("PPE",stats["decode"]["ppe"]),
          ("SPU в слоях",stats["decode"]["body"]),
          ("SPU везде",stats["decode"]["all"])]
    line,label,divider=canvas(975)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-08",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Распаковка весов на шести SPU",34,INK,True)
    label(36,138,"Матрицы считают SPU во всех трёх режимах  ·  192 МиБ  ·  без предзагрузки",18,SOFT)
    divider(165)
    label(36,208,"Распаковка",17,SOFT,True)
    label(244,208,"Второй токен, с",17,SOFT,True)
    label(690,208,"Медиана",17,SOFT,True,True)
    label(852,208,"Диапазон",17,SOFT,True,True)
    label(1004,208,"Ток/с",17,SOFT,True,True)
    hi=max(r["timers"]["seconds"]["median"] for _,r in rows)
    for i,(name,r) in enumerate(rows):
        y=257+i*54
        c=(SOFT,BLUE,GREEN)[i]
        t=r["timers"]["seconds"]
        label(36,y+6,name,19,c if i==2 else INK,i==2)
        bar(line,244,y,332*t["median"]/hi,c)
        label(690,y+6,fmt(t["median"],3),20,INK,True,True)
        label(852,y+6,fmt(t["min"],3)+"…"+fmt(t["max"],3),17,SOFT,False,True)
        label(1004,y+6,fmt(r["decode_tps"],3),20,c,True,True)
    label(36,421,"Для каждой строки пять повторов запроса в одной сессии, по 18 входных токенов.",17,SOFT)
    divider(449)
    label(36,496,"От запроса до первого токена",26,INK,True)
    label(1004,496,"По одному замеру на длину, с",17,SOFT,end=True)
    for i,key in enumerate(("ppe","all")):
        curve=stats["sweep"][key]["curve"]
        y=592+i*45
        c=GREEN if i else SOFT
        label(36,y,"SPU везде" if i else "PPE",19,c,True)
        for j,r in enumerate(curve):
            at=359+j*161
            if not i:
                label(at,546,str(r["prompt"])+" ток.",17,SOFT,False,True)
            label(at,y,fmt(r["ttft_s"],2),21,c,True,True)
    divider(678)
    label(36,726,"Как проходит один шаг генерации",26,INK,True)
    actual=sorted((r for r in data["runs"]["decode"]["all"]["events"] if r.get("step")==1),
                  key=lambda r:r["seconds"])[2]
    total=actual["seconds"]
    label(36,766,"SPU везде  ·  шаг с медианной задержкой "+fmt(total,3)+" с  ·  без времени передачи весов",18,SOFT)
    x=36
    parts=[("Копия и подкачка",actual["unpack"],BLUE),("Вытеснение",actual["pageout"],GOLD),
           ("Слои и выход",actual["body"]+actual["head"],GREEN)]
    parts.append(("Прочее",total-sum(d for _,d,_ in parts),SOFT))
    for i,(name,d,c) in enumerate(parts):
        width=968*d/total
        line.append(f'<rect x="{x:.2f}" y="793" width="{width:.2f}" height="31" fill="{c}"/>')
        x+=width
        at=(36,305,555,828)[i]
        label(at,872,name,17,c,True)
        label(at,911,fmt(d,3)+" с",24,INK,True)
        label(at,943,fmt(d/total*100,1)+"%",18,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-08"
    draw(audit.read(d/"summary.json"),d/"packed.svg")
