"""Recheck archived hardware comparisons offline, including failure paths."""
from pathlib import Path
import copy
import hashlib
import struct
import sys
import tempfile
import unittest
from xml.etree import ElementTree
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"toolchain"))
import report
import spu
import spu_chart


class NativeSpu(unittest.TestCase):
    def series(self,uid):
        return report.read(spu_chart.BASE/uid/"summary.json")

    def test_archives(self):
        for uid in ("A03-01S","A03-01","A03-02S","A03-02","A03-03","A03-03B"):
            s=self.series(uid)
            self.assertEqual(spu.analyze(s),s["stats"])
            self.assertEqual(s["tools"][-1].split()[0],spu.IMAGE)
            self.assertEqual(len(s["spu_after"]),6)
            self.assertTrue(all(x.startswith("idle ") for x in s["spu_after"]))
        a,b=self.series("A03-03"),self.series("A03-03B")
        self.assertEqual(a["output_hashes"],b["output_hashes"])
        self.assertEqual(a["hashes"]["controller"],b["hashes"]["controller"])

    def test_incomplete_or_shared(self):
        s=self.series("A03-02")
        for key,v in (("mask",0),("echoes",127),("batch",0),("batch_ns",0)):
            bad=copy.deepcopy(s)
            bad["samples"][5][key]=v
            with self.assertRaises(ValueError):
                spu.analyze(bad)
        s["samples"][5]["mask"]=31
        with self.assertRaises(ValueError):
            spu.analyze(s)
        for uid in ("A03-01","A03-02","A03-03B"):
            s=self.series(uid)
            with self.assertRaises(ValueError):
                spu.analyze(dict(s,samples=s["samples"][:-1]))
            s["after"]["pswpin"]+=1
            with self.assertRaises(ValueError):
                spu.analyze(s)

    def test_compare_different_maxima(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            sums=[]
            for name,value in (("ppe.logits",2.0),("spu.logits",1.75)):
                binary=struct.pack(">f",value)+bytes(4*31999)
                (base/name).write_bytes(binary)
                sums.append(hashlib.sha256(binary).hexdigest()+"  "+name)
            (base/"output.sha256").write_text("\n".join(sums))
            (base/"resource.txt").write_text("Head test peak RSS 12345 KiB\n")
            row=dict(backend="ref",reference_id=0,argmax=0,different=0,mean_abs=0,max_abs=0)
            s=dict(samples=[row,dict(row,backend="spu1",different=1,mean_abs=.25/32000,max_abs=.25)])
            spu.compare_head(base,s)
            s["samples"][1]["argmax"]=1
            with self.assertRaises(ValueError):
                spu.compare_head(base,s)

    def test_chart(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/"chart.svg"
            series=[self.series(k) for k in ("A03-01","A03-02","A03-03B")]
            spu_chart.render(*series,dest)
            ElementTree.parse(dest)
            self.assertEqual(dest.read_bytes(),(spu_chart.BASE/"spu-01.svg").read_bytes())
            series[1]["stats"]["1"]["gflops"]["median"]=4
            with self.assertRaises(ValueError):
                spu_chart.render(*series,dest)


if __name__=="__main__":
    unittest.main()
