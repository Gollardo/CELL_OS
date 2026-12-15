"""Cross-check archived batches, exact lane identity and throughput."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import audit
import batch_audit as qa
import batch_graph as graph
import batch_live


class AuditBatches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=qa.ARCHIVE/"Q07-15"
        cls.data=audit.read(cls.base/"summary.json")
        cls.prev=audit.read(qa.ARCHIVE/"Q07-14/summary.json")

    def test_summary(self):
        actual=qa.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        self.assertEqual(sum(r["tokens"] for r in actual["runs"].values()),242)
        self.assertEqual(sum(r["steps"] for r in actual["runs"].values()),133)
        self.assertEqual(len(actual["pairs"]),5)
        for g in actual["widths"].values():
            self.assertEqual(g["decode_s"]["n"],5)
            self.assertGreaterEqual(g["min_available_kib"],32768)
        self.assertEqual(actual["widths"]["1"]["scale"],1)
        self.assertGreater(actual["widths"]["4"]["scale"],3.5)
        self.assertLess(actual["paired"]["batch_s"]["max"],actual["paired"]["serial_s"]["min"])
        self.assertLess(actual["paired"]["batch_mib"]["max"],actual["paired"]["serial_mib"]["min"])

    def test_invalid_steps(self):
        for idx,key,val in ((3,"reader_blocks",1<<30),(3,"reader_blocks",-1),(3,"swapin",-1),
                            (3,"warm",2),(4,"hdd_read",32<<20),(4,"logical",1),
                            (4,"task_read",0),(4,"steps",1),(-3,"cell_mC",70000),
                            (-2,"read",32<<20),(-2,"write",16<<20),(-1,"status",1),
                            (3,"positions",81),(5,"lengths",[22,18,24,18]),(5,"task",1),
                            (7,"lanes",[0,3]),(7,"ids",[17,17]),(7,"positions",4),
                            (5,"seconds",float("inf")),(3,"body",9),(0,"batch",False)):
            item=copy.deepcopy(self.data["runs"]["pilot"])
            item["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.check_run("pilot",item,self.data["compiler"]["packed-multi"],self.prev)

    def test_untraced(self):
        item=audit.read(self.base/"plain.json")
        self.assertEqual(item["summary"],batch_live.verify(item))
        item["events"][3]["ids"]=[16,1249,2810,31615]
        with self.assertRaises(ValueError):
            batch_live.verify(item)

    def test_isolation(self):
        for k in ("hidden","logits"):
            item=copy.deepcopy(self.data["runs"]["pair0"])
            item["step_hashes"][k][-1]="different"
            with self.assertRaises(ValueError):
                qa.check_run("pair0",item,self.data["compiler"]["packed-wire"],self.prev)
            item=copy.deepcopy(self.data["runs"]["pair0"])
            item["vectors"][k]["max_rel"]=.002
            with self.assertRaises(ValueError):
                qa.check_run("pair0",item,self.data["compiler"]["packed-wire"],self.prev)

    def test_replies(self):
        for key,val in (("text","different"),("finish","limit"),("computed_s",1)):
            item=copy.deepcopy(self.data["runs"]["pair0"])
            item["replies"][-1]["answers"][0][key]=val
            with self.assertRaises(ValueError):
                qa.check_run("pair0",item,self.data["compiler"]["packed-wire"],self.prev)

    def test_wrong_mode(self):
        item=copy.deepcopy(self.data["runs"]["width0"])
        item["events"][0]["wire"]=False
        with self.assertRaises(ValueError):
            qa.check_run("width0",item,self.data["compiler"]["packed-wire"],self.prev)

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"batch.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"batch.svg").read_bytes())
            altered=copy.deepcopy(self.data)
            altered["summary"]["paired"]["batch_s"]["median"]=1
            with self.assertRaises(ValueError):
                graph.draw(altered,f)


if __name__=="__main__":
    unittest.main()
