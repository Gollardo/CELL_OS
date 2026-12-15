"""Plot empirical, per-thread PPE roofs from a validated microbenchmark report."""
import json
import math
from pathlib import Path
import sys

def draw(summary):
    roof=json.loads(summary.read_text())["roofline"]
    x=lambda a: 104+92*math.log2(a*4)
    y=lambda b: 436-49*math.log2(b*8)
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="950" height="532" viewBox="0 0 950 532">',
         '<rect width="100%" height="100%" fill="#10212a"/>',
         '<g font-family="system-ui,sans-serif" fill="#ecf2f1" font-size="15">',
         '<text x="30" y="35" font-size="21" font-weight="bold">CELL · PPE / FP32</text>',
         '<text x="30" y="60">Измеренные ориентиры · GFLOP/с</text>']
    for i in range(-2,6):
        a=x(2**i)
        svg.append(f'<path d="M{a},84 V436" stroke="#304753"/>')
        svg.append(f'<text x="{a}" y="459" text-anchor="middle">{2**i:g}</text>')
    for i in range(-3,5):
        b=y(2**i)
        svg.append(f'<path d="M104,{b} H748" stroke="#304753"/>')
        svg.append(f'<text x="90" y="{b+5}" text-anchor="end">{2**i:g}</text>')
    svg.append(f'<path d="M{x(.5)},84 V436" stroke="#a2b3bc" stroke-dasharray="4,4"/>')
    for t,col in [(1,"#56dcc4"),(2,"#ffca73")]:
        for op in ("vmx","scalar"):
            r=roof[f"{op}/{t}"]
            line="VMX" if op=="vmx" else "FP32"
            k=r["knee_flop_byte"]
            p=r["compute_gflops"]
            g=r["scalar_gemv_measured_gflops"]
            style='stroke-dasharray="7,5"' if op=="vmx" else ""
            start=max(.25,.125/r["read_gbs"])
            svg.append(f'<path d="M{x(start)},{y(start*r["read_gbs"])} L{x(k)},{y(p)} H748" fill="none" stroke="{col}" stroke-width="2.5" {style}/>')
            offset=-5 if t==2 else 5
            svg.append(f'<text x="759" y="{y(p)+5+offset}" fill="{col}">{line} ×{t} · {p:.2f}</text>')
        svg.append(f'<circle cx="{x(.5)}" cy="{y(g)}" r="6" fill="{col}"/>')
        svg.append(f'<text x="{x(.5)+15}" y="{y(g)+5}" fill="{col}">GEMV ×{t} · {g:.3f}</text>')
    svg.extend(['<text x="104" y="494">Интенсивность · FLOP/байт</text>',
                '<text x="415" y="494">×1 и ×2 обозначают число потоков PPE</text>',
                '<text x="104" y="517" fill="#b9c9cc">Для GEMV учтены только байты весов. Скорость чтения измерена на массиве 16 МиБ.</text>',
                '</g></svg>'])
    summary.with_name("roofline.svg").write_text("\n".join(svg)+"\n")

if __name__=="__main__":
    draw(Path(sys.argv[1]))
