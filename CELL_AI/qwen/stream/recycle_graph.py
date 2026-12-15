"""Plot measured pageout costs without treating small differences as gains."""
from graph import BASE
import audit
from recycle_audit import RECYCLE
import scan_graph
import warm_audit


def draw(data,dest):
    scan_graph.draw(data,dest,RECYCLE,"Q07-13","Как часто освобождать страницы",
                    "Порог, МиБ",2,previous=warm_audit.analyze)


if __name__=="__main__":
    d=BASE/"Q07-13"
    draw(audit.read(d/"summary.json"),d/"recycle.svg")
