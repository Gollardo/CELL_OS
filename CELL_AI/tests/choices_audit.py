"""Audit all 72 predictions without tokenizers, model files or a PS3."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import audit
import choices_audit as qa
import choices_graph as graph


class AuditChoices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=qa.ARCHIVE/"Q09-02"
        cls.data=audit.read(cls.base/"summary.json")

    def test_summary(self):
        actual=qa.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        self.assertEqual(actual["single_lane_match"],4)
        for k,r in actual["runs"].items():
            self.assertEqual(r["outer_read"],0)
            self.assertEqual(r["rewrite_pages"],0)
            self.assertEqual(r["task_read"],r["swap_read"])
        for k,total,both,normalized in (("letters",12,0,12),("names",12,4,12),("short",9,1,11)):
            r=actual["formats"][k]
            self.assertEqual(r["strict"],dict(correct=total,both=both,families=0))
            self.assertEqual(r["normalized"],dict(correct=normalized,both=both,families=0))
        self.assertEqual(actual["formats"]["letters"]["normalized_first"],24)

    def test_scorer(self):
        src=qa.cases.records("names")
        correct=[r["expected"] for r in src]
        self.assertEqual(qa.grade(src,correct)["strict"],dict(correct=24,both=12,families=6))
        self.assertEqual(qa.grade(src,[" "+w.upper()+" " for w in correct])["normalized"]["families"],6)
        self.assertEqual(qa.grade(src,[" "+w.upper()+" " for w in correct])["strict"]["correct"],0)
        self.assertEqual(qa.grade(src,[r["labels"][0] for r in src])["normalized"]["both"],0)
        self.assertEqual(qa.grade(src,["max"]*24)["strict"],dict(correct=2,both=1,families=0))
        with self.assertRaises(ValueError):
            qa.grade(src,correct[:-1])

    def test_mutations(self):
        for path,value in (
            (("events",0,"weights"),"x"),(("events",0,"binary"),"wrong"),
            (("events",6,"seconds"),float("nan")),(("events",3,"lanes"),[1,0]),
            (("events",3,"prompt"),0),(("events",3,"cell_mC"),70000),
            (("events",-3,"hdd_read"),32<<20),(("events",-1,"status"),1),
            (("choices",9,"labels"),["A","C"]),(("choices",6,"index"),5),
            (("choices",5,"candidate_ids"),[32,32]),(("choices",10,"candidate_ids"),[32,34]),
            (("choices",10,"top_score"),float("inf")),(("choices",2,"scores"),[0.,0.]),
            (("replies",0,"answers",1,"text"),"B"),(("step_hashes","hidden",3),"changed"),
            (("step_hashes","logits",2),"changed"),(("vectors","hidden","max_rel"),1.0)):
            data=copy.deepcopy(self.data)
            node=data["runs"]["letters0"]
            for key in path[:-1]:
                node=node[key]
            node[path[-1]]=value
            with self.subTest(path=path),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_key_and_text(self):
        data=copy.deepcopy(self.data)
        data["tasks"]["names"][0]["expected"]="min"
        with self.assertRaises(ValueError):
            qa.analyze(data)
        data=copy.deepcopy(self.data)
        run=data["runs"]["names1"]
        run["replies"][0]["answers"][0]["text"]="left"
        run["choices"][0]["text"]="left"
        with self.assertRaises(ValueError):
            qa.analyze(data)

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"choices.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"choices.svg").read_bytes())
            altered=copy.deepcopy(self.data)
            altered["summary"]["formats"]["names"]["strict"]["correct"]=24
            with self.assertRaises(ValueError):
                graph.draw(altered,f)


if __name__=="__main__":
    unittest.main()
