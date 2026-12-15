"""Compare the tensor schedule with four continuous prefetch distances."""
from graph import BASE
import audit
from lead_audit import LEAD
import scan_graph
import scan_audit


def draw(data,dest):
    scan_graph.draw(data,dest,LEAD,"Q07-11","На сколько мегабайт опережать расчёт",
                    "Окно, МиБ",6,"По матрицам",scan_audit.analyze)


if __name__=="__main__":
    d=BASE/"Q07-11"
    draw(audit.read(d/"summary.json"),d/"lead.svg")
