"""Verify passive accounting without Linux devices, trace files or a model."""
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
from meter import Meter,COUNTERS
import meter_audit as qa
import meter_graph as graph


class Accounting(unittest.TestCase):
    def setUp(self):
        self.base=qa.ARCHIVE/"Q07-14"
        self.data=audit.read(self.base/"summary.json")

    def test_stats(self):
        actual=qa.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        for r in actual.values():
            self.assertEqual(r["task_read"],r["swap_read"])
            self.assertEqual(r["engine_read"],0)
            self.assertLess(r["release_read"],r["outer_read"])
            self.assertGreater(r["reader_read"],r["task_read"]*.999)
        self.assertEqual(actual["decode"]["rewrite_pages"],7)
        self.assertEqual(actual["live"]["correct"],2)
        self.assertEqual(actual["decode"]["timers"]["seconds"]["n"],5)

    def test_invalid_steps(self):
        for idx,key,val in ((3,"reader_blocks",1<<30),(3,"reader_blocks",-1),(3,"swapin",-1),
                            (3,"warm",2),(4,"hdd_read",32<<20),(4,"logical",1),
                            (4,"task_read",0),(4,"task_write",-1),(-3,"cell_mC",70000),
                            (-2,"read",32<<20),(-2,"write",16<<20),(-1,"status",1)):
            data=copy.deepcopy(self.data)
            data["runs"]["live"]["events"][idx][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):
                qa.analyze(data)

    def test_meter(self):
        row=dict.fromkeys(COUNTERS,12)
        row.update(event="ready",logical=0)
        meter=Meter()
        meter.observe(row)
        for key in COUNTERS:
            for val in (None,1,1.3,True):
                with self.subTest(key=key,val=val),self.assertRaises(ValueError):
                    meter.observe(dict(row,**{key:val}))

    def test_no_subtraction_from_budget(self):
        meter=Meter()
        row=dict.fromkeys(COUNTERS,0)
        row.update(event="account",logical=0,task_read=2<<30,pswpin=1<<19)
        meter.observe(row)
        with self.assertRaises(ValueError):
            meter.observe(dict(row,hdd_read=32<<20))

    def test_outer(self):
        for v in ([],[[100,1],[100,1]],[[123,20],[-1,0]]):
            self.data["runs"]["decode"]["outer_sectors"]=v
            with self.assertRaises(ValueError):
                qa.analyze(self.data)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"snapshot"
            line="1 2 3 4 5 6 7 8 9 10 11\n"
            p.write_text("temp: 123\n"+line)
            self.assertEqual(qa.outer_file(p),[3,7])
            p.write_text(line*2)
            with self.assertRaises(ValueError):
                qa.outer_file(p)

    def test_binary_and_vectors(self):
        self.data["runs"]["sweep"]["step_hashes"]["hidden"][2]="changed"
        with self.assertRaises(ValueError):
            qa.analyze(self.data)
        self.data=audit.read(self.base/"summary.json")
        self.data["compiler"][3]=self.data["compiler"][3].replace("-DCELL_METER","")
        with self.assertRaises(ValueError):
            qa.analyze(self.data)

    def test_choice(self):
        for extra in (["--warm","touch"],["--recycle-mib","2"],["--keeper-probe"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--meter",*extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"meter.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"meter.svg").read_bytes())
            self.data["summary"]["live"]["outer_read"]=0
            with self.assertRaises(ValueError):
                graph.draw(self.data,f)


if __name__=="__main__":
    unittest.main()
