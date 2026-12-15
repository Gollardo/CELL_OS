"""Replay the Q07-04 measurements offline without sending anything to PS3."""
from pathlib import Path
import copy
import json
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import window_audit as wa
import window_graph as graph
import audit

ARCHIVE=ROOT/"benchmarks/accelerator/Q07-04"


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((ARCHIVE/"summary.json").read_text())

    def test_replay_respects_smaller_explicit_budgets(self):
        import agent
        from contextlib import redirect_stderr
        import io
        from unittest.mock import patch
        for flag in ("--tokens","--limit"):
            with patch.object(sys,"argv",["agent","--window-replay",flag,"4"]), \
                    patch.object(agent,"ssh") as ssh,redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as exc:
                agent.main()
            ssh.assert_not_called()
            self.assertEqual(exc.exception.code,2)

    def test_abort(self):
        p=self.data["pilot"]["events"]
        self.assertEqual(p[-2]["reason"],"memory")
        self.assertLess(p[-2]["min_available_kib"],32768)
        self.assertEqual(p[-2]["logical"],0)
        self.assertEqual(p[-2]["hdd_read"],0)
        with self.assertRaises(ValueError):
            wa.summary(p)

    def test_replay(self):
        r=self.data["replay"]
        self.assertEqual(r["summary"],wa.summary(r["events"]))
        self.assertEqual(r["vectors"]["logits"]["count"],2*151936)
        self.assertEqual(r["vectors"]["hidden"]["count"],2*24*896)
        rows=wa.verify(r["events"])
        self.assertEqual([x["id"] for x in rows],[16]+[15]*20)
        for key in wa.MODES:
            batch=[x for x in rows[1:] if wa.mode(x)==key]
            self.assertEqual(len(batch),5)
            self.assertGreaterEqual(r["summary"][key]["available_kib"],32768)

    def test_bad_round(self):
        for k,bad in (("id",1),("zone_mib",176),("floor_kib",0),("bytes",512),("swapin",-1)):
            events=copy.deepcopy(self.data["replay"]["events"])
            row=next(x for x in events if x.get("step")==1)
            row[k]=bad
            with self.assertRaises(ValueError):
                wa.summary(events)

    def test_generation(self):
        live=self.data["live"]
        rows=wa.verify(live["events"])
        self.assertEqual(live["metrics"],audit.metrics(rows))
        tasks=live["tasks"]
        self.assertEqual(len(tasks),4)
        self.assertEqual([t["text"] for t in tasks],[r["text"] for r in live["replies"]])
        self.assertTrue(all("id" not in x for x in rows))
        for i,t in enumerate(tasks):
            self.assertEqual(t["exact"],t["eos"] and t["text"]==t["expected"])
            self.assertAlmostEqual(t["seconds"],sum(x["seconds"] for x in rows if x["task"]==i))
        self.assertTrue(all(not r["replay"] and wa.mode(r)==live["events"][0]["window"] for r in rows))
        self.assertNotIn("vectors",live)

    def test_memory(self):
        for key in ["live","replay"]:
            event=self.data[key]["events"]
            self.assertEqual(event[-3]["logical"],0)
            self.assertEqual(event[-3]["hdd_read"],0)
            self.assertEqual(event[-3]["zram_kib"],0)
            self.assertLess(event[-3]["hdd_write"],16<<20)
            self.assertGreaterEqual(event[-3]["min_available_kib"],32768)
            self.assertNotIn("pid",event[0])
        self.assertLessEqual(self.data["replay"]["vectors"]["logits"]["max_abs"],.01)
        self.assertLessEqual(self.data["replay"]["vectors"]["hidden"]["max_rel"],.001)

    def test_chart(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"window.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(ARCHIVE/"window.svg").read_bytes())


if __name__=="__main__":
    unittest.main()
