"""Audit the archived paired prefix data without a model or network."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import audit
import prefix_audit as qa
import prefix_graph as graph


class AuditPrefix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=qa.ARCHIVE/"Q07-16"
        cls.data=audit.read(cls.base/"summary.json")
        cls.prev=audit.read(qa.ARCHIVE/"Q07-14/summary.json")

    def test_summary(self):
        actual=qa.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        self.assertEqual(actual["paired"]["speedup"]["n"],5)
        self.assertEqual(actual["paired"]["saved"]["min"],236)
        self.assertLess(actual["paired"]["warm_s"]["max"],actual["paired"]["cold_s"]["min"])
        for name in ("ps3","bf16"):
            self.assertEqual([actual[name][k] for k in ("a","correct","both")],[8,4,0])

    def test_bad_cache(self):
        for i,k,v in ((3,"cached",47),(3,"positions",0),(3,"reset",0),(3,"prompt",50),
                      (6,"cached",0),(6,"positions",47),(6,"reader_blocks",1<<30),
                      (7,"cell_mC",70000),(6,"seconds",float("inf")),(6,"id",33),
                      (-3,"hdd_read",32<<20),(-2,"write",16<<20),(-1,"status",1)):
            item=copy.deepcopy(self.data["runs"]["pair1"])
            item["events"][i][k]=v
            with self.subTest(key=k),self.assertRaises(ValueError):
                qa.check_run("pair1",item,self.data,self.prev)

    def test_identity(self):
        for name in ("decode","boundary","pair4"):
            for key in ("logits","hidden"):
                item=copy.deepcopy(self.data["runs"][name])
                item["step_hashes"][key][1]="altered"
                with self.assertRaises(ValueError):
                    qa.check_run(name,item,self.data,self.prev)
        item=copy.deepcopy(self.data["runs"]["pair0"])
        item["replies"][0]["text"]="B"
        with self.assertRaises(ValueError):
            qa.check_run("pair0",item,self.data,self.prev)

    def test_order_and_answers(self):
        for key,value in (("text","B"),("top",33),("difference",0.0),("b",float("nan"))):
            data=copy.deepcopy(self.data)
            data["runs"]["pair2"]["choices"][0][key]=value
            with self.assertRaises(ValueError):
                qa.analyze(data)

    def test_binary(self):
        data=copy.deepcopy(self.data)
        data["compiler"][3]=data["compiler"][3].replace("-DCELL_PREFIX","")
        with self.assertRaises(ValueError):
            qa.analyze(data)

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"prefix.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"prefix.svg").read_bytes())
            altered=copy.deepcopy(self.data)
            altered["summary"]["ps3"]["correct"]=8
            with self.assertRaises(ValueError):
                graph.draw(altered,f)


if __name__=="__main__":
    unittest.main()
