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
import recycle_audit as qa
from prefetch_audit import ARCHIVE
from tuning import RECYCLE, match_recycle, schedule_index
import recycle_graph as graph


class Recycle(unittest.TestCase):
    def setUp(self):
        self.base=ARCHIVE/"Q07-13"
        self.data=audit.read(self.base/"summary.json")

    def test_probe(self):
        for idx,key,val in ((3,"floor_kib",32767),(3,"swapout",-1),(7,"warm",0),(3,"evict_peak",4096),(3,"evictions",15),
                            (3,"checks",76),(3,"check_s",-1),
                            (3,"jobs",125),(3,"seconds",float("inf")),
                            (-3,"max_vram_kib",225281),(-2,"read",-1)):
            data=copy.deepcopy(self.data)
            data["probe"]["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_live_parser(self):
        rows=[r for r in self.data["probe"]["events"] if "step" in r]
        for i,r in enumerate(rows):
            self.assertTrue(match_recycle(r,RECYCLE[schedule_index(i)]))
            self.assertFalse(match_recycle(r,RECYCLE[(schedule_index(i)+1)%5]))
            self.assertFalse(match_recycle(dict(r,populate=191),RECYCLE[schedule_index(i)]))

    def test_stats(self):
        actual=qa.analyze(self.data)
        self.assertEqual(actual,self.data["summary"])
        probe=[e for e in self.data["probe"]["events"] if e.get("swapout")]
        self.assertEqual([(e["step"],e["swapout"]) for e in probe],[(8,1)])
        self.assertEqual(actual["traffic"]["rewrite_pages"],1)
        self.assertEqual(probe[0]["recycle_mib"],10)
        reads=[(e["steps"],e["hdd_read"]) for e in self.data["runs"]["live"]["events"]
               if e.get("event")=="account"]
        self.assertEqual(reads,[(1,0),(2,0),(3,5070848)]+[(s,10919936) for s in range(4,13)])
        self.assertEqual(actual["live"]["hdd_read"],10919936)
        for key in ("decode","sweep","live"):
            self.assertEqual(actual[key]["rewrite_pages"],0)
        self.assertEqual(actual["decode"]["timers"]["seconds"]["n"],5)
        for group in actual["scan"].values():
            self.assertEqual(group["timers"]["seconds"]["n"],5)
        self.assertEqual(actual["scan"]["2"]["wins"],0)
        self.assertEqual(actual["scan"]["2"]["speedup"],1)
        self.assertLess(actual["decode"]["ttft_s"],2.5)

    def test_small_budget(self):
        for arg in ("--tokens","--limit"):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--recycle-probe",arg,"25"]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_binary(self):
        self.data["compiler"][3]=self.data["compiler"][3].replace("-DCELL_RECYCLE","")
        with self.assertRaises(ValueError):
            qa.analyze(self.data)

    def test_choice(self):
        for extra in (["--spu-int4","body"],["--prefetch-pages","384"],["--spu-body","all"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--recycle-mib","2",*extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_invalid_steps(self):
        for idx,key,val in ((3,"replay",1),(3,"prompt",25),(3,"largest",512),(3,"touches",0),(3,"lead_mib",4),
                            (3,"reader_s",9),(3,"will",192),(3,"populate",192),(3,"rmajor",-1),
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
            f=Path(d)/"recycle.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"recycle.svg").read_bytes())
            self.data["summary"]["decode"]["ttft_s"]-=1
            with self.assertRaises(ValueError):
                graph.draw(self.data,f)


if __name__=="__main__":
    unittest.main()
