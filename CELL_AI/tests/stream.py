"""Replay the Qwen disk and memory experiments. No console or weights required."""
from pathlib import Path
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import stage
import audit
import graph
import agent


class Traffic(unittest.TestCase):
    def setUp(self):
        self.report=json.loads((ROOT/"benchmarks/accelerator/Q07-03/summary.json").read_text())

    def test_budget(self):
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/"budget"
            subprocess.run(["cc","-std=c11","-O2",str(ROOT/"tests/read_budget.c"),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)
        s=self.report
        self.assertLessEqual(s["campaign_read"],16<<30)
        self.assertLessEqual(s["campaign_write"],2176<<20)
        blocked=s["trials"]["denied"]["events"]
        self.assertEqual(blocked[2]["reason"],"logical_reads")
        self.assertEqual(blocked[-1]["hdd_read"],0)

    def test_vectors(self):
        for d in [self.report["live"],*(r for k,r in self.report["trials"].items() if k!="denied")]:
            for key,unit in (("logits",151936),("hidden",24*896)):
                item=d["vectors"][key]
                self.assertEqual(item["count"],unit*sum("step" in x for x in d["events"]))
                self.assertLessEqual(item["max_rel"],.001)
                if key=="logits":
                    self.assertLessEqual(item["max_abs"],.01)

    def test_resident(self):
        r=self.report["trials"]["memory"]
        self.assertEqual(r["events"][1]["hdd_read"],r["events"][-1]["hdd_read"])
        for x in r["events"]:
            self.assertEqual(x.get("bytes",0),0)
        e=self.report["live"]["events"]
        self.assertEqual(e[-3]["logical"],0)
        self.assertEqual(e[-3]["hdd_read"],0)
        self.assertEqual(e[-3]["steps"],15)
        self.assertLessEqual(e[-3]["steps"],e[0]["budget"])
        self.assertEqual(e[-2]["read"],228*1024)
        self.assertEqual(e[-2]["write"],368*1024)
        self.assertLessEqual(e[-3]["hdd_write"],e[-2]["write"])
        for i,task in enumerate(self.report["live"]["tasks"]["neg64"]):
            self.assertEqual([x["id"] for x in e if "step" in x and x["task"]==i],task["ids"])
        self.assertEqual(e[-2]["event"],"released")
        self.assertEqual(e[-1]["status"],0)
        self.assertTrue(all(not x.get("bytes",0) for x in e))
        self.assertEqual(sum(r.get("event")=="task" for r in e),6)
        self.assertTrue(all(not x.get("zram_kib",0) for x in e))

    def test_read_estimate(self):
        for d in self.report["trials"].values():
            spec=d["spec"]
            size=self.report["formats"][spec["mode"]]["bytes"]
            self.assertLessEqual(d["events"][-1]["logical"],agent.predict(size,sum(spec["sizes"])))
        self.assertEqual(agent.predict(988065536,128),126487068672)

    def test_guards(self):
        for n in (0,-3,65537,True,0.5,2.4,"3",None):
            with self.assertRaises(ValueError):
                agent.count(n,65536)
        for v in ("..","/tmp",".qstream.a/../abc","x"):
            with self.assertRaises(ValueError):
                stage.private(v)
        with self.assertRaises(ValueError):
            audit.audit_rows(self.report["trials"]["pipe-1"]["events"][:-1])
        for k,bad in (("cell_mC",71000),("max_vram_kib",230000),("min_available_kib",1)):
            events=copy.deepcopy(self.report["trials"]["pipe-1"]["events"])
            events[-1][k]=bad
            with self.assertRaises(ValueError):
                audit.audit_rows(events)

    def test_audit(self):
        t=self.report["trials"]
        for key,d in t.items():
            rows=audit.audit_rows(d["events"])
            if key!="denied":
                self.assertEqual(audit.metrics(rows),d["metrics"])
        self.assertEqual(audit.aggregate(t),self.report["summary"])
        t["orig-1"]["vectors"]["logits"]["sha256"]="0"*64
        with self.assertRaises(ValueError):
            audit.aggregate(t)

    def test_status(self):
        from unittest.mock import patch
        from contextlib import redirect_stdout
        import io
        with tempfile.TemporaryDirectory() as d,patch.object(agent,"LIVE",Path(d)):
            p=Path(d)/"sessions"/"test"
            p.mkdir(parents=True)
            out=io.StringIO()
            (p/"events.jsonl").write_text('{"event":"start","pid":12,"budget":8}\n'
                '{"event":"task","steps":3,"hdd_read":0}\n{"event":')
            with redirect_stdout(out):
                agent.status()
            s=json.loads(out.getvalue())
            self.assertEqual((s["remaining"],s["tasks"],s["closed"]),(5,1,False))

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"stream.svg"
            graph.draw(self.report,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(ROOT/"benchmarks/accelerator/Q07-03/stream.svg").read_bytes())


if __name__=="__main__":
    unittest.main()
