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
import quad_test as qt
import quad_audit as qa
import quad_graph as graph


class Quad(unittest.TestCase):
    def setUp(self):
        self.base=qa.ARCHIVE/"Q07-07"
        self.data=audit.read(self.base/"summary.json")

    def test_plan(self):
        for n,d in qt.SHAPES:
            self.assertEqual(qt.plan(n,d),d)
        for n,d in ((4864,4864),(0,128),(896,127),(896,4865)):
            with self.assertRaises(ValueError):
                qt.plan(n,d)
        with self.assertRaises(ValueError):
            qt.check_program(bytes(1696))

    def test_conflicts(self):
        for extra in (["--window","192"],["--prefetch-pages","384"],["--prefill","tile-reg"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--spu-body","all",*extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_device_arithmetic(self):
        for idx,key,val in ((0,"peak",.0001),(8,"rel",.002),(1,"n",4864),
                            (-2,"max_vram_kib",225281),(-1,"read",-1)):
            data=copy.deepcopy(self.data)
            data["arithmetic"]["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_stats(self):
        result=qa.analyze(self.data)
        self.assertEqual(result,self.data["summary"])
        for r in result["decode"].values():
            self.assertEqual(r["timers"]["seconds"]["n"],5)
        self.assertLess(result["decode"]["all"]["timers"]["seconds"]["max"],
                        result["decode"]["tile-reg"]["timers"]["seconds"]["min"])

    def test_invalid_steps(self):
        for idx,key,val in ((3,"replay",1),(3,"prompt",25),(3,"largest",512),
                            (3,"seconds",float("nan")),(3,"id",15),(3,"floor_kib",1),
                            (0,"weights","changed"),(-3,"hdd_read",32<<20),(-3,"rsx_mC",70000),
                            (-2,"write",-1),(-1,"status",1)):
            data=copy.deepcopy(self.data)
            data["runs"]["decode"]["all"]["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_unstable(self):
        for k in ("hidden","logits"):
            data=copy.deepcopy(self.data)
            data["runs"]["decode"]["all"]["step_hashes"][k][-1]="different"
            with self.assertRaises(ValueError):
                qa.analyze(data)
            data=copy.deepcopy(self.data)
            data["runs"]["live"]["all"]["vectors"][k]["max_rel"]=.002
            with self.assertRaises(ValueError):
                qa.analyze(data)

    def test_chart(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"quad.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"quad.svg").read_bytes())
            self.data["summary"]["repeat"]["all"]["ttft_s"]-=1
            with self.assertRaises(ValueError):
                graph.draw(self.data,f)


if __name__=="__main__":
    unittest.main()
