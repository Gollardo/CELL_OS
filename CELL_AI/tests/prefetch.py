"""Regression checks for the Q07-05 client, page counts and saved device runs."""
from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import agent
import audit
import prefetch_audit as pa
import prefetch_graph as graph


class Prefetch(unittest.TestCase):
    def setUp(self):
        self.base=pa.ARCHIVE/"Q07-05"
        self.data=audit.read(self.base/"summary.json")

    def test_page_alignment(self):
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/"prefetch"
            subprocess.run(["cc","-Wall","-Wextra","-std=c11","-Werror","-O2",
                            str(ROOT/"tests/prefetch.c"),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)

    def test_early_rejection(self):
        for args in (["--prefetch-probe","all","--tokens","10"],
                     ["--prefetch-probe","256","--limit","5"],
                     ["--prefetch-pages","-1"],["--prefetch-pages","all","--window","176"],
                     ["--prefetch-probe","256","--window-replay"]):
            with patch.object(agent,"ssh") as call, patch.object(sys,"argv",["test"]+args), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                agent.main()
            call.assert_not_called()
            self.assertEqual(exc.exception.code,2)

    def test_caps_without_network(self):
        for cap in pa.CAPS:
            with patch.object(agent,"ssh") as call, \
                    patch.object(sys,"argv",["test","--prefetch-pages",cap,"--estimate"]), \
                    patch.object(agent,"BUILD",self.base), \
                    patch.object(Path,"read_text",return_value='{"modes":{"seq16":{"bytes":1},"seq8":{"bytes":1},"seq4":{"bytes":1}}}'), \
                    redirect_stdout(io.StringIO()) as output:
                agent.main()
            call.assert_not_called()
            self.assertIn("0 file bytes for weights",output.getvalue())

    def test_statistics(self):
        stats=pa.analyze(self.data)
        self.assertEqual(stats,self.data["summary"])
        self.assertEqual(stats["0"]["jobs"],0)
        self.assertEqual(stats["all"]["jobs"],125)
        self.assertEqual(stats["all"]["largest"],566)
        self.assertEqual(stats["all"]["touches"],48404)
        self.assertEqual(stats["256"]["largest"],256)
        self.assertEqual(stats["256"]["touches"],24710)
        self.assertEqual(stats["384"]["largest"],384)
        self.assertEqual(stats["384"]["touches"],34566)
        for k,r in self.data["runs"].items():
            e=r["events"]
            self.assertEqual(e[-3]["logical"],0)
            self.assertEqual(e[-3]["zram_kib"],0)
            self.assertNotIn("pid",e[0])
            self.assertEqual(e[-3]["steps"],11)
            self.assertGreaterEqual(stats[k]["headroom_mib"],0)
            self.assertLessEqual(stats[k]["min_s"],stats[k]["fixed_s"])
            self.assertGreaterEqual(stats[k]["max_s"],stats[k]["fixed_s"])

    def test_reject_out_of_bounds_or_wrong_policy(self):
        e=self.data["runs"]["256"]["events"]
        for key,bad in (("zone_mib",184),("touches",24709),("largest",257),("jobs",126),
                        ("page_cap",-1),("replay",1),("id",0),("floor_kib",32767),
                        ("bytes",1),("ahead",0)):
            row=next(x for x in e if "step" in x)
            with patch.dict(row,{key:bad}), self.assertRaises(ValueError):
                pa.analyze(self.data)
        with patch.dict(e[-3],{"logical":1}),self.assertRaises(ValueError):
            pa.analyze(self.data)
        with patch.dict(e[-1],{"status":3}),self.assertRaises(ValueError):
            pa.analyze(self.data)

    def test_reject_changed_vectors(self):
        for k in ("logits","hidden"):
            v=self.data["runs"]["all"]["vectors"][k]
            with patch.dict(v,{"sha256":"0"*64}),self.assertRaises(ValueError):
                pa.analyze(self.data)

    def test_live(self):
        live=self.data["live"]
        self.assertEqual(pa.verify_live(self.data,live),live["metrics"])
        with patch.dict(live["replies"][0],{"text":"123"}),self.assertRaises(ValueError):
            pa.verify_live(self.data,live)
        with patch.dict(live["events"][3],{"page_cap":10000}),self.assertRaises(ValueError):
            pa.verify_live(self.data,live)

    def test_rebuild_chart(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"prefetch.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/f.name).read_bytes())


if __name__=="__main__":
    unittest.main()
