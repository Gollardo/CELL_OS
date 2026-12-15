"""Plot measured prompt costs and mark which group is repeated."""
from graph import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt, finish, bar
import prefill_audit as pa
import audit

NAMES={"scalar":"Скалярный PPE","control":"Q07-05 · контроль","shared":"Одна пара барьеров",
       "tile":"Блок 4 × 8","tile-reg":"4 × 8 с регистрами"}


def draw(data,dest):
    stats=pa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    group=stats["repeat"]
    modes=[m for m in NAMES if m in group]
    target="tile-reg"
    h=870+len(modes)*48
    line,label,divider=canvas(h)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q07-06",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,102,"Время до первого токена на PS3",34,INK,True)
    label(36,142,"Вход из 18 токенов  ·  5 повторов  ·  веса уже загружены  ·  время в секундах",18,SOFT)
    divider(170)
    label(36,209,"Расчёт матриц",17,SOFT,True)
    label(306,209,"До первого токена",17,SOFT,True)
    label(797,209,"Медиана",17,SOFT,True,True)
    label(1004,209,"Мин. … макс.",17,SOFT,True,True)
    hi=max(s["ttft_s"] for s in group.values())
    for i,m in enumerate(modes):
        r=group[m]["timers"]["seconds"]
        y=248+i*48
        c=GREEN if m==target else BLUE if m=="control" else SOFT
        label(36,y+6,NAMES[m],19,c if m==target else INK,m==target)
        bar(line,306,y,392*r["median"]/hi,c)
        label(797,y+6,fmt(r["median"]),20,INK,True,True)
        label(1004,y+6,fmt(r["min"])+" … "+fmt(r["max"]),18,SOFT,False,True)
    top=y+44
    divider(top)
    label(36,top+46,"Как меняется ожидание с длиной входа",25,INK,True)
    label(36,top+81,"Один проход на длину с тем же вопросом. Комментарий в начале увеличивает вход.",18,SOFT)
    label(36,top+128,"Токены",17,SOFT,True)
    label(175,top+128,"Q07-05",17,BLUE,True)
    label(295,top+128,"4 × 8 с регистрами",17,GREEN,True)
    label(807,top+128,"Время, с",17,SOFT,True,True)
    label(1004,top+128,"Ускорение",17,SOFT,True,True)
    a=stats["sweep"]["control"]["curve"]
    b=stats["sweep"][target]["curve"]
    hi=max(r["ttft_s"] for r in a+b)
    for i,(before,after) in enumerate(zip(a,b)):
        y=top+171+i*68
        label(36,y+7,str(before["prompt"]),22,INK,True)
        for t,offset,c in ((before["ttft_s"],-12,BLUE),(after["ttft_s"],12,GREEN)):
            bar(line,175,y+offset,514*t/hi,c)
            label(807,y+offset+6,fmt(t),18,c,True,True)
        label(1004,y+7,fmt(before["ttft_s"]/after["ttft_s"])+"×",22,INK,True,True)
    divider(y+49)
    label(36,y+95,"Полный ответ 1024 с EOS",19,SOFT)
    label(36,y+137,fmt(group["control"]["answer_s"])+" → "+fmt(group[target]["answer_s"])+" с",28,INK,True)
    label(422,y+95,"До первого токена",19,SOFT)
    label(422,y+137,fmt(group[target]["speedup"])+"×",28,GREEN,True)
    label(727,y+95,"Мин. XDR на 18 токенах",19,SOFT)
    label(727,y+137,fmt(group[target]["min_available_kib"]/1024)+" МиБ",28,INK,True)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-06"
    draw(audit.read(d/"summary.json"),d/"prefill.svg")
