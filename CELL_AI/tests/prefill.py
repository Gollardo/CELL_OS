"""Recompute the archived Q07-06 comparison and reject invalid controls."""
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
import prefill_audit as pa
import prefill_graph as graph


class Prefill(unittest.TestCase):
    def setUp(self):
        self.data=audit.read(pa.ARCHIVE/"Q07-06/summary.json")

    def test_bad_arguments(self):
        for extra in (["--window","192"],["--prefetch-pages","384"],["--window-replay"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--prefill","tile-reg",*extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_aggregate(self):
        d=pa.analyze(self.data)
        self.assertEqual(self.data["summary"],d)
        self.assertEqual(set(d["repeat"]),set(pa.BATCH))
        for st in d["repeat"].values():
            self.assertEqual(st["timers"]["seconds"]["n"],5)
        self.assertLess(d["repeat"]["tile-reg"]["timers"]["seconds"]["max"],
                        d["repeat"]["control"]["timers"]["seconds"]["min"])
        for st in d["sweep"].values():
            self.assertEqual([x["prompt"] for x in st["curve"]],pa.LENGTHS)
        self.assertEqual(self.data["loops"]["tile"]["lvewx"],16)
        self.assertEqual(self.data["loops"]["tile-reg"]["lvx"],12)
        self.assertNotIn("stvx",self.data["loops"]["tile-reg"])

    def test_guards(self):
        for idx,key,value in ((3,"floor_kib",32767),(3,"id",15),(3,"prompt",25),
                              (3,"seconds",float("nan")),(3,"jobs",0),(3,"page_cap",256),
                              (3,"replay",1),(0,"weights","changed"),(0,"binary","changed"),
                              (-3,"hdd_read",32<<20),(-3,"cell_mC",70000),
                              (-2,"write",-1),(-1,"status",1)):
            data=copy.deepcopy(self.data)
            data["runs"]["repeat"]["tile-reg"]["events"][idx][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                pa.analyze(data)

    def test_scalar_segments(self):
        for key,value in (("budget",9),("weights","changed"),("binary","changed")):
            data=copy.deepcopy(self.data)
            data["runs"]["repeat"]["scalar"]["more"][0][key]=value
            with self.assertRaises(ValueError):
                pa.analyze(data)

    def test_traces(self):
        for series in ("repeat","sweep"):
            for name in pa.UNITS:
                for key,val in (("sha256","altered"),("max_rel",.01),("count",1)):
                    data=copy.deepcopy(self.data)
                    data["runs"][series]["tile-reg"]["vectors"][name][key]=val
                    with self.subTest(series=series,name=name,key=key),self.assertRaises(ValueError):
                        pa.analyze(data)

    def test_chart(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"prefill.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(pa.ARCHIVE/"Q07-06/prefill.svg").read_bytes())
            self.data["summary"]["repeat"]["tile-reg"]["ttft_s"]-=1
            with self.assertRaises(ValueError):
                graph.draw(self.data,f)


if __name__=="__main__":
    unittest.main()
