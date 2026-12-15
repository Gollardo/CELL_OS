"""Plot measured accelerator latencies and one actual median decode step."""
from graph import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt, finish, bar
import quad_audit as qa
import audit


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    old=audit.read(BASE/"Q07-06/summary.json")["summary"]
    rows=[("PPE · Q07-05",old["repeat"]["control"]),
          ("PPE · Q07-06",old["repeat"]["tile-reg"]),
          ("SPU · только вход",stats["repeat"]["prefill"]),
          ("SPU · вход и вывод",stats["repeat"]["all"])]
    line,label,divider=canvas(1090)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-07",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Шесть SPU в слоях трансформера",34,INK,True)
    label(36,138,"18 входных токенов  ·  5 замеров первого шага  ·  один ответ 1024 с EOS  ·  без загрузки",18,SOFT)
    divider(165)
    label(36,203,"Матрицы",17,SOFT,True)
    label(286,203,"Первый токен, с",17,SOFT,True)
    label(804,203,"Медиана",17,SOFT,True,True)
    label(1004,203,"Весь ответ, с",17,SOFT,True,True)
    hi=max(r["ttft_s"] for _,r in rows)
    for i,(name,r) in enumerate(rows):
        y=248+i*51
        c=GREEN if i==3 else BLUE if i==1 else SOFT
        label(36,y+6,name,19,c if i==3 else INK,i==3)
        bar(line,286,y,408*r["ttft_s"]/hi,c)
        label(804,y+6,fmt(r["ttft_s"]),20,INK,True,True)
        label(1004,y+6,fmt(r["answer_s"]),20,INK,True,True)
    divider(449)
    label(36,495,"Следующий токен в одинаковом контексте",26,INK,True)
    label(36,532,"Пять повторов второй позиции ответа  ·  медиана и диапазон времени",18,SOFT)
    base=stats["decode"]["tile-reg"]["timers"]["seconds"]["median"]
    for i,(key,name) in enumerate((("tile-reg","Матрицы на PPE"),("all","Матрицы на SPU"))):
        s=stats["decode"][key]
        t=s["timers"]["seconds"]
        y=581+58*i
        c=GREEN if i else BLUE
        label(36,y+6,name,19,INK,True)
        bar(line,278,y,300*t["median"]/base,c)
        label(675,y+6,fmt(t["median"],3)+" с",19,INK,True,True)
        label(849,y+6,fmt(t["min"],3)+"…"+fmt(t["max"],3),17,SOFT,False,True)
        label(1004,y+6,fmt(s["decode_tps"],3)+" ток/с",19,c,True,True)
    divider(685)
    label(36,731,"Куда уходит время с SPU",26,INK,True)
    actual=sorted((r for r in data["runs"]["decode"]["all"]["events"] if r.get("step")==1),
                  key=lambda r:r["seconds"])[2]
    total=actual["seconds"]
    label(36,770,"Один шаг с медианной задержкой "+fmt(total,3)+" с  ·  память и вычисления",18,SOFT)
    x=36
    parts=[("Распаковка INT4",actual["unpack"],BLUE),("Вытеснение",actual["pageout"],GOLD),
           ("Ожидание данных",actual["io"],"#c4abe8"),("Матрицы",actual["body"]+actual["head"],GREEN)]
    parts.append(("Прочее",total-sum(d for _,d,_ in parts),SOFT))
    for i,(name,d,c) in enumerate(parts):
        width=968*d/total
        line.append(f'<rect x="{x:.2f}" y="806" width="{width:.2f}" height="31" fill="{c}"/>')
        x+=width
        at=(36,241,433,660,844)[i]
        label(at,886,name,17,c,True)
        label(at,928,fmt(d,3)+" с",24,INK,True)
        label(at,962,fmt(d/total*100,1)+"%",18,SOFT)
    divider(993)
    label(36,1049,"64 входных токена  ·  до первого ответа",20,INK,True)
    seq=[old["sweep"][k]["curve"][-1] for k in ("control","tile-reg")]
    seq.append(stats["sweep"]["prefill"]["curve"][-1])
    label(1004,1049," → ".join(fmt(c["ttft_s"]) for c in seq)+" с",25,GREEN,True,True)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-07"
    draw(audit.read(d/"summary.json"),d/"quad.svg")
