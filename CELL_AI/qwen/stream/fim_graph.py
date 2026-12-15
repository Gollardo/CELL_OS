"""Show what changes when the set of allowable completions is known."""
import audit
from graph import BASE, GREEN, BLUE, SOFT, INK, canvas, fmt, finish
import fim_audit as qa


def draw(data,dest):
    stats=qa.analyze(data)
    if stats!=data["summary"]:
        raise ValueError("unverified measurements")
    line,label,divider=canvas(951)
    label(36,43,"CELL.ACCELERATOR    /    PS3    /    Q09-03",17,GREEN,True)
    label(1004,43,"Qwen2.5-Coder-0.5B-Instruct   ·   INT4",17,SOFT,end=True)
    label(36,98,"Какой токен пропущен в функции C?",34,INK,True)
    label(36,141,"Одна позиция на функцию   ·   12 функций   ·   одинаковый вход для двух способов выбора",18,SOFT)
    divider(170)
    for x,name in ((36,"Что пропущено"),(200,"Выбор из"),(462,"Верно"),(835,"Ответов"),(1004,"Пар целиком")):
        label(x,220,name,17,SOFT,True,x>700)
    for i,(mode,title) in enumerate((("name","Имя"),("operator","Оператор"))):
        for j,(kind,way,color) in enumerate((("greedy","всех токенов",BLUE),("two","двух вариантов",GREEN))):
            y=276+i*133+j*49
            stat=stats[mode][kind]
            if not j:
                label(36,y,title,20,INK,True)
            label(200,y,way,19,INK)
            line.append(f'<rect x="390" y="{y-15}" width="310" height="16" rx="4" fill="#334853"/>')
            if stat["correct"]:
                line.append(f'<rect x="390" y="{y-15}" width="{310*stat["correct"]/12:.1f}" height="16" rx="4" fill="{color}"/>')
            label(835,y,f'{stat["correct"]} / 12',20,color,True,True)
            label(1004,y,f'{stat["families"]} / 6',20,INK,True,True)
    divider(496)
    label(36,545,"Как модель ошиблась на побитовом ИЛИ",24,INK,True)
    label(36,596,"unsigned OR(unsigned x, unsigned y) { return x  ▢  y; }",23,INK,True)
    for x,name in ((36,"Вариант"),(432,"Оценка модели"),(1004,"Комментарий")):
        label(x,651,name,17,SOFT,True,x>36)
    row=data["runs"]["operator"]["choices"][3]
    for i,(token,value,comment,color) in enumerate((
            (row["text"],row["top_score"],"Свободный выбор",BLUE),
            (row["labels"][0],row["scores"][0],"Выбор из двух",GREEN),
            (row["labels"][1],row["scores"][1],"Требовался по условию",INK))):
        y=702+i*43
        label(36,y,token.strip(),22,color,True)
        label(432,y,fmt(value,3),20,color,True,True)
        label(1004,y,comment,19,INK,end=True)
    divider(828)
    label(36,872,"Один расчёт на PS3. Два допустимых варианта задаёт программа проверки.",18,INK,True)
    label(36,914,"Засчитано точное совпадение одного токена с начальным пробелом. Сгенерированный код не запускался.",17,SOFT)
    finish(line,dest)


if __name__=="__main__":
    d=BASE/"Q09-03"
    draw(audit.read(d/"summary.json"),d/"fim.svg")
