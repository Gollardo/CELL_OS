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
import lead_audit as qa
from prefetch_audit import ARCHIVE
import lead_graph as graph
import lan_audit


class Lead(unittest.TestCase):
    def setUp(self):
        self.base=ARCHIVE/"Q07-11"
        self.data=audit.read(self.base/"summary.json")

    def test_probe(self):
        for idx,key,val in ((3,"floor_kib",32767),(3,"swapout",-1),(7,"lead_mib",0),
                            (3,"jobs",192),(3,"seconds",float("inf")),
                            (-3,"max_vram_kib",225281),(-2,"read",-1)):
            data=copy.deepcopy(self.data)
            data["probe"]["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_stats(self):
        actual=qa.analyze(self.data)
        self.assertEqual(actual,self.data["summary"])
        for key in ("decode","sweep","traffic"):
            self.assertEqual(actual[key]["rewrite_pages"],0)
        # The global counters advanced on step 11 during concurrent diagnostics.
        self.assertEqual(actual["live"]["rewrite_pages"],1)
        self.assertEqual(actual["live"]["hdd_read"],1523712)
        self.assertEqual(actual["decode"]["timers"]["seconds"]["n"],5)
        for group in actual["scan"].values():
            self.assertEqual(group["timers"]["seconds"]["n"],5)
        self.assertGreater(actual["decode"]["speedup"],1)
        self.assertEqual(actual["scan"]["6"]["wins"],5)

    def test_lan(self):
        repeat=audit.read(self.base/"lan.json")
        self.assertEqual(lan_audit.analyze(repeat,self.data),repeat["summary"])
        self.assertEqual(repeat["summary"]["hdd_read"],0)
        self.assertEqual(repeat["summary"]["rewrite_pages"],0)
        repeat["run"]["events"][0]["binary"]="changed"
        with self.assertRaises(ValueError):
            lan_audit.analyze(repeat,self.data)

    def test_small_budget(self):
        for arg in ("--tokens","--limit"):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--lead-probe",arg,"25"]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_binary(self):
        self.data["compiler"][3]=self.data["compiler"][3].replace("-DCELL_LEAD","")
        with self.assertRaises(ValueError):
            qa.analyze(self.data)

    def test_choice(self):
        for extra in (["--spu-int4","body"],["--prefetch-pages","384"],["--spu-body","all"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--lead-mib","6",*extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_invalid_steps(self):
        for idx,key,val in ((3,"replay",1),(3,"prompt",25),(3,"largest",512),(3,"touches",48404),(3,"lead_mib",4),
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
            f=Path(d)/"lead.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"lead.svg").read_bytes())
            self.data["summary"]["decode"]["ttft_s"]-=1
            with self.assertRaises(ValueError):
                graph.draw(self.data,f)


if __name__=="__main__":
    unittest.main()
