"""Plot measured paired repetitions alongside ordinary generation."""
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import scan_audit as qa
import keeper_audit
import audit


def draw(data,dest,exp=qa.SCAN,phase="Q07-10",title="Сколько страниц читать заранее",
         legend="Лимит",highlight=-1,zero="Отключено",previous=keeper_audit.analyze,names=None):
    old=audit.read(BASE/exp.previous/"summary.json")
    stats=qa.analyze(data,exp)
    if stats!=data["summary"] or previous(old)!=old["summary"]:
        raise ValueError("unverified measurements")
    line,label,divider=canvas(978)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    "+phase,17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,title,34,INK,True)
    label(36,140,"Одно и то же продолжение  ·  25 повторов в меняющемся порядке  ·  ниже время — лучше",18,SOFT)
    divider(165)
    label(36,210,legend,17,SOFT,True)
    label(236,210,"Секунды на следующую позицию",17,SOFT,True)
    label(811,210,"Медиана",17,SOFT,True,True)
    label(1004,210,"Мин. XDR, МиБ",17,SOFT,True,True)
    runs=[r for r in data["probe"]["events"] if r.get("step",0)>0]
    lo=min(x["seconds"] for x in runs)
    hi=max(x["seconds"] for x in runs)
    def xpos(t):
        return 239+426*(t-lo)/(hi-lo)
    for i,cap in enumerate(exp.caps):
        key=str(cap)
        r=stats["scan"][key]
        med=r["timers"]["seconds"]["median"]
        times=sorted(x["seconds"] for x in runs if x[exp.field]==cap)
        y=261+59*i
        c=GREEN if cap==highlight else SOFT if cap==exp.caps[0] else BLUE
        name=names[cap] if names else ("Вся матрица" if cap==-1 else key if cap else zero)
        label(36,y+7,name,19,c,True)
        line.append(f'<path d="M{xpos(times[0]):.2f} {y} H{xpos(times[-1]):.2f}" stroke="{c}" stroke-width="2"/>')
        for t in times:
            radius=7 if t==med else 4
            line.append(f'<circle cx="{xpos(t):.2f}" cy="{y}" r="{radius}" fill="{c}"/>')
        label(811,y+6,fmt(med,3),20,c,True,True)
        label(1004,y+6,fmt(r["min_available_kib"]/1024,1),20,INK,False,True)
    label(239,545,fmt(lo,3),16,SOFT)
    label(665,545,fmt(hi,3),16,SOFT,end=True)
    divider(576)
    label(36,626,"Проверка на обычных запросах",26,INK,True)
    label(36,666,"Время после доставки модели  ·  18 позиций на входе  ·  один полный ответ 1024 с EOS",17,SOFT)
    for x,h in zip((393,585,788,1004),("Ток/с","Первый","Второй","Ответ")):
        label(x,720,h,17,SOFT,True,True)
    for i,(name,s) in enumerate(((exp.previous,old["summary"]["decode"]),(phase,stats["decode"]))):
        y=769+i*49
        c=GREEN if i else INK
        label(36,y,name,20,c,True)
        values=(fmt(s["decode_tps"],3),fmt(s["ttft_s"])+" с",
                fmt(s["timers"]["seconds"]["median"],3)+" с",fmt(s["answer_s"])+" с")
        for x,t in zip((393,585,788,1004),values):
            label(x,y,t,22,c,True,True)
    divider(856)
    label(36,908,"На четырёх коротких задачах",19,INK,True)
    label(1004,908,fmt(old["summary"]["live"]["compute_s"])+" с → "+fmt(stats["live"]["compute_s"])+" с",23,GREEN,True,True)
    label(36,949,"Сравнение времени вычислений. Те же две правильные задачи из четырёх.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q07-10"
    draw(audit.read(d/"summary.json"),d/"scan.svg")
