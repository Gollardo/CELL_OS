"""Plot answer accuracy and robustness to changing the input and label order."""
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import choices_audit as qa
import choices_cases as cases
import audit


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    line,label,divider=canvas(939)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q09-02",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Может ли модель различить две операции?",32,INK,True)
    label(36,141,"12 выражений C   ·   по два порядка вариантов   ·   три инструкции   ·   один токен на ответ",18,SOFT)
    divider(170)
    modes=tuple(zip(cases.MODES,("Буква A или B","Название","Краткий запрос")))
    for x,name in zip((36,436,648,830,1004),("Инструкция","Верно","Оба порядка","Обе функции","Время, с")):
        label(x,215,name,17,SOFT,True,x>36)
    for i,(mode,name) in enumerate(modes):
        y=267+i*50
        fmtdata=stats["formats"][mode]
        raw=fmtdata["strict"]
        label(36,y,name,19,INK,True)
        for x,key,n in ((436,"correct",24),(648,"both",12),(830,"families",6)):
            label(x,y,f"{raw[key]} / {n}",20,GREEN if key=="both" else INK,True,True)
        label(1004,y,fmt(fmtdata["seconds"],2),20,BLUE,True,True)
    divider(406)
    label(36,452,"Какие функции распознаны при обоих порядках?",22,INK,True)
    label(36,492,"Каждый столбец объединяет две противоположные операции. Верны обе, одна или ни одной.",18,SOFT)
    for i,(_,_,one,two) in enumerate(cases.PAIRS):
        x=330+122*i
        label(x,546,one,17,SOFT,True)
        label(x,570,two,17,SOFT,True)
    for j,(mode,name) in enumerate(modes):
        y=625+j*54
        label(36,y,name,19,INK,True)
        src=data["tasks"][mode]
        rows=[r for k in ("0","1") for r in data["runs"][mode+k]["choices"]]
        for i in range(6):
            x=330+122*i
            for b in (0,1):
                start=i*4+b*2
                good=all(rows[t]["text"]==src[t]["expected"] for t in (start,start+1))
                color=(GREEN if good else "#DDE3EA")
                line.append(f'<rect x="{x+25*b}" y="{y-16}" width="20" height="20" rx="4" fill="{color}"/>')
    label(36,785,"Зелёный квадрат означает два верных ответа. Слева первая операция, справа вторая.",17,SOFT)
    divider(816)
    label(36,862,"Даже дважды верное max ничего не доказывает, если min тоже назван max.",20,INK,True)
    label(36,904,"Сравнение с точным текстом ответа. Время включает вычисления всех 24 ответов без загрузки.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q09-02"
    draw(audit.read(d/"summary.json"),d/"choices.svg")
