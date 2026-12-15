"""Render the paused CELL.ACCELERATOR results from the committed measurements."""
import json
from pathlib import Path
from statistics import median
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[2]
ARCHIVE=ROOT/"benchmarks/accelerator"
OUT=ROOT/"build/q717"


def read(key):
    return json.loads((ARCHIVE/key/"summary.json").read_text())


def gather():
    tiny=read("A05-11B")["stats"]
    first=read("A00-01")["stats"]["PS3/archive/run1–3"]
    old=read("Q00-01")["stats"]["scalar"]
    q=read("Q07-14")
    per_run=[]
    for name in ("decode","live"):
        steps=[r for r in q["runs"][name]["events"] if "step" in r and r["task"]==0]
        if [r["id"] for r in steps]!=[16,15,17,19,151645] or any(r["prompt"]!=18 for r in steps):
            raise ValueError("the reference response changed")
        times=[r["seconds"] for r in steps]
        per_run.append(dict(time=sum(times),rate=4/sum(times[1:])))
    rates=[tiny[f"PS3/{k}/warm"]["decode_tps"]["median"] for k in ("ref","class8","spu6b")]
    qrate=median(r["rate"] for r in per_run)
    qtime=median(r["time"] for r in per_run)
    q14=q["summary"]["decode"]
    second=[r for r in q["runs"]["decode"]["events"] if r.get("step")==1]
    batch=read("Q07-15")["summary"]
    prefix=read("Q07-16")["summary"]["paired"]
    rank=read("Q07-17")["summary"]["single"]
    return dict(first=first["decode_tps"]["median"],tiny=rates,tiny_gain=rates[-1]/rates[0],
                tiny_wall=[tiny[f"PS3/{k}/warm"]["wall_s"]["median"] for k in ("ref","spu6b")],
                qwen=[old["decode_tps"]["median"],read("Q06-01")["stats"]["expanded"]["decode_tps"]["median"],qrate],qwen_gain=qrate/old["decode_tps"]["median"],
                qwen_wall=[old["total_s"]["median"],qtime],qwen_observations=per_run,
                qwen_second=q14["decode_tps"],matmul_share=median((r["body"]+r["head"])/r["seconds"] for r in second),
                batch_rate=batch["widths"]["4"]["decode_tps"]["median"],
                queue=[batch["paired"][k]["median"] for k in ("serial_s","batch_s")],
                prefix=[prefix[k]["median"] for k in ("cold_s","warm_s")],
                choice=[rank[k]["seconds"]["median"] for k in ("full","selected")])


def fmt(x,digits=2):
    return f"{x:.{digits}f}".replace(".",",")


def chart(d):
    navy="#122942"
    ink="#182d42"
    muted="#50677d"
    green="#007969"
    blue="#235db0"
    grey="#7890a5"
    s=['<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="730" viewBox="0 0 1120 730" role="img" aria-labelledby="tit desc">',
       '<title id="tit">Две модели на PS3</title>',
       '<desc id="desc">Генерация одного ответа в токенах в секунду. У каждой модели своя шкала. Ниже дано время для трёх отдельных задач Qwen.</desc>']
    def box(x,y,w,h,fill,r=0):
        s.append(f'<rect x="{x}" y="{y}" width="{w:.3f}" height="{h}" rx="{r}" fill="{fill}"/>')
    def label(x,y,t,size=17,c=ink,bold=400,anchor="start"):
        s.append(f'<text x="{x}" y="{y}" fill="{c}" text-anchor="{anchor}" font-family="DejaVu Sans, Arial, sans-serif" font-size="{size}" font-weight="{bold}">{escape(t)}</text>')
    box(0,0,1120,730,"#f1f5f8")
    box(0,0,1120,104,navy)
    label(35,42,"CELL.ACCELERATOR   /   PS3",25,"#ffffff",700)
    label(1082,41,"13–15 декабря 2026",18,"#b9d1e7",400,"end")
    label(35,78,"Скорость продолжения одного ответа, токенов/с. У каждой модели своя шкала.",19,"#d1e4f2")
    for x,title,sub,values,c,gain,times,foot in (
        (28,"TinyStories 15M","FP32  ·  64 токена  ·  первый опыт "+fmt(d["first"])+" ток/с",d["tiny"],green,d["tiny_gain"],d["tiny_wall"],"Полный запуск, прогретый кэш"),
        (570,"Qwen2.5-Coder 0.5B","18 токенов на входе  ·  1024 и EOS",d["qwen"],blue,d["qwen_gain"],d["qwen_wall"],"Расчёт ответа, без подготовки сеанса")):
        box(x,124,522,330,"#ffffff",12)
        label(x+22,164,title,24,ink,700)
        label(x+500,164,fmt(gain)+"×",28,c,700,"end")
        label(x+22,194,sub,16,muted)
        names=["PPE","PPE SIMD","PPE + 6 SPU"] if c==green else ["PPE · BF16","6 SPU · BF16","6 SPU · INT4"]
        for i,(name,v) in enumerate(zip(names,values)):
            y=227+i*42
            color=c if i==len(names)-1 else grey
            label(x+22,y+17,name,16)
            box(x+159,y,236,21,"#e8eef3",3)
            box(x+159,y,236*v/max(values),21,color,3)
            label(x+497,y+17,fmt(v,3 if c==green else 4),18,ink,700,"end")
        box(x+22,357,478,1,"#dbe5ed")
        label(x+22,387,foot,16,muted)
        label(x+22,425,fmt(times[0],3 if c==green else 2)+" с   →   "+fmt(times[1],3 if c==green else 2)+" с",25,c,700)
    box(28,474,1064,196,"#ffffff",12)
    label(50,511,"Qwen   /   отдельные режимы",21,ink,700)
    label(790,511,"До",16,muted,400,"end")
    label(1044,511,"После",16,muted,400,"end")
    for i,(name,k) in enumerate((("Очередь из четырёх разных запросов","queue"),
                                ("Восемь запросов с общим началом","prefix"),
                                ("Выбор из десяти цифр, один запрос","choice"))):
        y=554+43*i
        digits=3 if k=="choice" else 2
        label(50,y,name,18)
        label(790,y,fmt(d[k][0],digits)+" с",18,muted,400,"end")
        label(872,y,"→",20,muted)
        label(1044,y,fmt(d[k][1],digits)+" с",18,blue,700,"end")
    label(35,706,"A05-11B   /   Q00-01   /   Q07-14…17      •      Реальная консоль. Время подготовки сеанса Qwen — около 12 с.",15,muted)
    return "\n".join(s+["</svg>"])+"\n"


if __name__=="__main__":
    d=gather()
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/"progress.svg").write_text(chart(d))
    print(json.dumps(d,indent=2,allow_nan=False))
