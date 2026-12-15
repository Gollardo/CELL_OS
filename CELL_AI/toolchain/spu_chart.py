"""Visualize real SPU timings. Keep throughput and classifier latency distinct."""
from attention_chart import BASE, GREEN, GOLD, BLUE, SOFT, INK, canvas, fmt
import report
import spu


def render(mail,dma,head,path):
    for series,kind in [(mail,"mail"),(dma,"dma"),(head,"head")]:
        if (series["mode"]!=kind or series["scope"]!="all" or
                series["tools"][-1].split()[0]!=spu.IMAGE or
                spu.analyze(series)!=series["stats"]):
            raise ValueError("unverified "+kind)
    line,label,divider=canvas(888)
    label(36,43,"CELL.ACCELERATOR    /    SPU    /    "+mail["id"]+"  ·  "+dma["id"]+"  ·  "+head["id"],17,GREEN,True)
    label(1004,43,"PS3   ·   Linux   ·   FP32",17,SOFT,end=True)
    label(36,98,"От одного SPU до шести",36,INK,True)
    label(36,135,"Синтетический тест  ·  матрица 8 × 288, 256 повторов на каждом SPU за одну команду",19,SOFT)
    divider(162)
    label(36,199,"SPU",18,SOFT,True)
    label(126,199,"Суммарно, GFLOP/с",18,SOFT,True)
    for x,title in [(640,"Ускорение S"),(803,"S / N"),(1004,"Обмен, мкс")]:
        label(x,199,title,18,SOFT,True,True)
    top=max(v["gflops"]["max"] for v in dma["stats"].values())
    for i in range(1,7):
        y=234+41*(i-1)
        s=dma["stats"][str(i)]
        usec=mail["stats"][str(i)]["roundtrip_us"]["median"]
        label(49,y+7,str(i),21,INK,True)
        val=s["gflops"]["median"]
        line.append(f'<rect x="126" y="{y-11}" width="{300*val/top}" height="22" rx="3" fill="{GREEN}"/>')
        label(493,y+7,fmt(val),21,INK,True,True)
        label(640,y+7,fmt(s["speedup"])+"×",20,INK,False,True)
        label(803,y+7,fmt(100*s["efficiency"],1)+"%",20,INK,False,True)
        label(1004,y+7,fmt(usec),20,INK,False,True)
    label(36,487,"Обмен измерен отдельно. PPE отправляет по одному слову каждому SPU и ждёт все ответы.",18,SOFT)
    divider(513)
    label(36,560,"Сколько занимает классификатор TinyStories",30,INK,True)
    label(36,597,"Один вектор  ·  32 000 строк × 288  ·  время в мс, меньше лучше  ·  медиана и диапазон",19,SOFT)
    data=head["stats"]
    scale=500/max(v["ms"]["max"] for v in data.values())
    for i,(k,title,col) in enumerate([("ref","PPE  ·  исходный",SOFT),("class8","PPE  ·  class8",GREEN),
                                       ("spu1","1 SPU",BLUE),("spu6","6 SPU",GOLD)]):
        y=641+i*43
        v=data[k]["ms"]
        label(36,y+7,title,20,INK,True)
        line.append(f'<rect x="232" y="{y-11}" width="{scale*v["median"]}" height="22" rx="3" fill="{col}"/>')
        lo=232+scale*v["min"]
        hi=232+scale*v["max"]
        line.append(f'<path d="M{lo} {y}H{hi} M{lo} {y-5}v10 M{hi} {y-5}v10" stroke="{INK}" stroke-width="2"/>')
        label(825,y+7,fmt(v["median"]),21,INK,True,True)
        label(1004,y+7,fmt(v["min"],1)+"–"+fmt(v["max"],1),18,SOFT,False,True)
    divider(804)
    label(36,838,"Время SPU включает копирование весов на PPE, 4 000 команд, DMA и сборку выходного вектора.",18,SOFT)
    label(36,867,"Создание контекстов и загрузка модели исключены. На каждый вариант приходится пять замеров.",18,SOFT)
    path.write_text("\n".join(line+["</g></svg>"])+"\n")


if __name__=="__main__":
    render(*(report.read(BASE/run/"summary.json") for run in ("A03-01","A03-02","A03-03B")),
           BASE/"spu-01.svg")
