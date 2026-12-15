"""Validate RSX counter provenance and independent Q07-14 equality offline."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import audit
import rsx_audit as qa
import rsx_graph as graph


class RSX(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=qa.ARCHIVE/"Q08-01"
        cls.data=audit.read(cls.base/"summary.json")

    def test_summary(self):
        actual=qa.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        self.assertEqual(sum(r["steps"] for r in actual.values()),43)
        self.assertEqual(sum(r["requested_mib"] for r in actual.values()),8778)
        self.assertEqual(sum(r["engine_read"] for r in actual.values()),0)
        self.assertEqual(sum(r["cache_write_steps"] for r in actual.values()),1)
        self.assertEqual(actual["decode"]["cache"]["misses"]["min"],812)
        self.assertEqual(actual["decode"]["cache"]["misses"]["max"],812)
        self.assertEqual(actual["control"]["cache"]["misses"]["median"],817)
        self.assertEqual(actual["decode"]["cache"]["requested_mib"]["median"],203)
        self.assertLess(actual["decode"]["timers"]["seconds"]["max"],actual["control"]["timers"]["seconds"]["min"])

    def test_corruption(self):
        for i,k,v in ((0,"rsx_stats",False),(0,"binary","stale"),(3,"rsx_hits",10000),
                      (3,"rsx_misses",0),(3,"rsx_sample_s",float("nan")),(3,"step",1),
                      (3,"head",10),(3,"swapin",-1),(3,"reader_blocks",1<<30),
                      (4,"zram_kib",1),(4,"rsx_mC",70000),(-2,"read",32<<20)):
            d=copy.deepcopy(self.data)
            d["runs"]["decode"]["events"][i][k]=v
            with self.subTest(key=k),self.assertRaises(ValueError):
                qa.analyze(d)

    def test_control(self):
        d=copy.deepcopy(self.data)
        d["runs"]["control"]["step_hashes"]["hidden"][1]="changed"
        with self.assertRaises(ValueError):
            qa.analyze(d)
        d=copy.deepcopy(self.data)
        d["platform"].remove("absent /dev/dri")
        with self.assertRaises(ValueError):
            qa.analyze(d)
        d=copy.deepcopy(self.data)
        d["compiler"]["prefetch"][3]=d["compiler"]["prefetch"][3].replace("-DCELL_RSX_STATS","")
        with self.assertRaises(ValueError):
            qa.analyze(d)

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"rsx.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"rsx.svg").read_bytes())
            altered=copy.deepcopy(self.data)
            altered["summary"]["decode"]["cache"]["misses"]["median"]=1
            with self.assertRaises(ValueError):
                graph.draw(altered,f)


if __name__=="__main__":
    unittest.main()
