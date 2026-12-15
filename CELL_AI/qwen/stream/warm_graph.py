"""Show page fault policies and cross-check ordinary generation."""
from graph import BASE
import audit
from warm_audit import WARM
import scan_graph
import lead_audit


def draw(data,dest):
    scan_graph.draw(data,dest,WARM,"Q07-12","Как загрузить страницы из VRAM",
                    "Способ",2,previous=lead_audit.analyze,
                    names=("Касание","Willneed","Populate","Оба вызова","Will + касание"))


if __name__=="__main__":
    d=BASE/"Q07-12"
    draw(audit.read(d/"summary.json"),d/"warm.svg")
