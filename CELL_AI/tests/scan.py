"""Exercise the archived hardware traces without images or network access."""
from contextlib import redirect_stderr
import copy
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import agent
import audit
import scan_audit as qa
import scan_graph as graph


class Scan(unittest.TestCase):
    def setUp(self):
        self.base=qa.ARCHIVE/"Q07-10"
        self.data=audit.read(self.base/"summary.json")

    def test_probe(self):
        for idx,key,val in ((3,"floor_kib",32767),(3,"swapout",-1),(7,"page_cap",0),
                            (3,"jobs",125),(3,"seconds",float("inf")),
                            (-3,"max_vram_kib",225281),(-2,"read",-1)):
            data=copy.deepcopy(self.data)
            data["probe"]["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_stats(self):
        actual=qa.analyze(self.data)
        self.assertEqual(actual,self.data["summary"])
        for key in ("decode","sweep","live","traffic"):
            self.assertEqual(actual[key]["rewrite_pages"],0)
        self.assertEqual(actual["decode"]["timers"]["seconds"]["n"],5)
        for group in actual["scan"].values():
            self.assertEqual(group["timers"]["seconds"]["n"],5)
        self.assertGreater(actual["decode"]["speedup"],1)
        self.assertEqual(actual["scan"]["-1"]["wins"],5)

    def test_small_budget(self):
        for arg in ("--tokens","--limit"):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--keeper-probe",arg,"25"]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_binary(self):
        self.data["compiler"][3]=self.data["compiler"][3].replace("-DCELL_SCAN","")
        with self.assertRaises(ValueError):
            qa.analyze(self.data)

    def test_choice(self):
        for extra in (["--spu-int4","body"],["--prefetch-pages","384"],["--spu-body","all"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--keeper-prefetch","all",*extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_invalid_steps(self):
        for idx,key,val in ((3,"replay",1),(3,"prompt",25),(3,"largest",512),
                            (3,"seconds",float("nan")),(3,"id",15),(3,"floor_kib",1),
                            (0,"weights","changed"),(-3,"hdd_read",32<<20),(-3,"rsx_mC",70000),
                            (-3,"pswpin",0),(-3,"pswpout",0),(3,"swapout",32),(-2,"write",-1),(-1,"status",1)):
            data=copy.deepcopy(self.data)
            data["runs"]["decode"]["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_unstable(self):
        for k in ("hidden","logits"):
            data=copy.deepcopy(self.data)
            data["probe"]["step_hashes"][k][-1]="different"
            with self.assertRaises(ValueError):
                qa.analyze(data)
            data=copy.deepcopy(self.data)
            data["runs"]["decode"]["step_hashes"][k][-1]="different"
            with self.assertRaises(ValueError):
                qa.analyze(data)
            data=copy.deepcopy(self.data)
            data["runs"]["live"]["vectors"][k]["max_rel"]=.002
            with self.assertRaises(ValueError):
                qa.analyze(data)

    def test_chart(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"scan.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"scan.svg").read_bytes())
            self.data["summary"]["decode"]["ttft_s"]-=1
            with self.assertRaises(ValueError):
                graph.draw(self.data,f)


if __name__=="__main__":
    unittest.main()
