"""Audit the archived insertions, candidate identities and device limits."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import audit
import fim_audit as qa
import fim_graph as graph


class AuditFIM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=qa.ARCHIVE/"Q09-03"
        cls.data=audit.read(cls.base/"summary.json")

    def test_summary(self):
        actual=qa.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        for k,g,t,pg,pt in (("name",0,9,0,3),("operator",5,11,2,5)):
            r=actual[k]
            self.assertEqual(r["input_tokens"],226)
            self.assertEqual(r["engine_read"],0)
            self.assertEqual(r["task_read"],r["swap_read"])
            self.assertEqual([r[a]["correct"] for a in ("greedy","two")],[g,t])
            self.assertEqual([r[a]["families"] for a in ("greedy","two")],[pg,pt])
            self.assertEqual(r["absolute_margin"]["n"],12)
        self.assertEqual(actual["operator"]["outer_read"],856*1024)
        self.assertEqual(actual["operator"]["rewrite_pages"],24)

    def test_reverse(self):
        for scores,ref in (([0.1,0.2],"y"),([-3.,-4.],"x"),([0.,0.],None)):
            labels=["x","y"]
            self.assertEqual(qa.choose(scores,labels),ref)
            self.assertEqual(qa.choose(scores[::-1],labels[::-1]),ref)
        with self.assertRaises(ValueError):
            qa.choose([0.,float("nan")],["x","y"])

    def test_mutations(self):
        for path,value in (
            (("events",0,"weights"),"x"),(("events",0,"fim"),False),
            (("events",6,"seconds"),float("nan")),(("events",3,"lanes"),[1,0]),
            (("events",3,"prompt"),0),(("events",3,"ids"),[0]*5),
            (("events",3,"cell_mC"),70000),(("events",-3,"hdd_read"),32<<20),
            (("events",-1,"status"),1),(("choices",9,"labels"),["A","C"]),
            (("choices",6,"index"),5),(("choices",7,"candidate_ids"),[32,32]),
            (("choices",10,"candidate_ids"),[32,34]),(("choices",10,"ranked"),"x"),
            (("choices",10,"top_score"),float("inf")),(("choices",2,"scores"),[0.,0.]),
            (("choices",2,"reference_scores"),[0.,0.]),(("choices",10,"text"),"!="),
            (("replies",0,"answers",1,"text"),"wrong"),(("vectors","hidden","max_rel"),1.0)):
            data=copy.deepcopy(self.data)
            node=data["runs"]["operator"]
            for key in path[:-1]:
                node=node[key]
            node[path[-1]]=value
            with self.subTest(path=path),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_prompt(self):
        data=copy.deepcopy(self.data)
        data["markers"]["<|fim_suffix|>"]=151659
        with self.assertRaises(ValueError):
            qa.analyze(data)
        data=copy.deepcopy(self.data)
        data["tasks"]["operator"][2]["expected"]=" |"
        with self.assertRaises(ValueError):
            qa.analyze(data)

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"fim.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"fim.svg").read_bytes())
            altered=copy.deepcopy(self.data)
            altered["summary"]["operator"]["two"]["correct"]=12
            with self.assertRaises(ValueError):
                graph.draw(altered,f)


if __name__=="__main__":
    unittest.main()
