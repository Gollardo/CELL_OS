"""Replay PS3 acceptance checks offline and exercise negative cases."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"toolchain"))
import hybrid
import hybrid_chart as chart
import report
import spu

LAST="A04-02B"


class Heterogeneous(unittest.TestCase):
    def test_command_sizes_and_hashes(self):
        for uid in ("A03-04","A03-05C","A03-06"):
            s=chart.archive(uid)
            self.assertEqual(spu.analyze(s),s["stats"])
            bad=copy.deepcopy(s)
            bad["samples"][-1]["commands"]+=1
            with self.assertRaises(ValueError):
                spu.analyze(bad)
            with self.assertRaises(ValueError):
                spu.analyze(dict(s,output_hashes=[spu.PPE,spu.PPE]))
        for uid in ("A03-05","A03-05B"):
            s=report.read(chart.BASE/uid/"rejected.json")
            with self.assertRaisesRegex(ValueError,"paging"):
                spu.analyze(s)
            self.assertNotIn("stats",s)

    def test_manifest(self):
        checks=hybrid.result_manifest().decode().splitlines()
        self.assertEqual(checks,[spu.OUTPUT.split()[0]+"  ppe.logits",hybrid.TEXT+"  ppe.txt"])

    def test_projection_address_ranges(self):
        src=(Path(__file__).resolve().parents[1]/"experiments/spu/stream.s").read_text()
        self.assertIn("il      $34,9344",src)
        self.assertIn("il      $26,9216",src)
        self.assertIn("il      $13,14592",src)
        for n in range(1,7):
            tiles=[]
            for base in range(0,4000,64*n):
                for i in range(n):
                    offset=base+i*64
                    if offset>=4000:
                        break
                    count=min(64,4000-offset)
                    cmd=(offset<<8)|count
                    tiles.extend(range(cmd>>8,(cmd>>8)+(cmd&255)))
            self.assertEqual(tiles,list(range(4000)))
            self.assertLessEqual(tiles[-1]*9216+9344,60816028)
            self.assertEqual(tiles[-1]*128+128,32000*16)
        raw=bytes((i%251 for i in range(9344)))
        for j in range(0,9216,16):
            pair=raw[j+16:j+48]
            self.assertEqual(bytes(pair[i] for i in range(12,28)),raw[28+j:44+j])

    def test_shadow(self):
        s=chart.archive("A04-01")
        hybrid.validate(s)
        for key in ("argmax_errors","positions","logits","workers","digest","max_abs"):
            bad=copy.deepcopy(s)
            bad["checks"][0][key]=2
            with self.assertRaises(ValueError):
                hybrid.validate(bad)
        for key,value in (("max_abs",0.00012),("above_0_0001",1)):
            bad=copy.deepcopy(s)
            for check in bad["checks"]:
                check[key]=value
            with self.assertRaises(ValueError):
                hybrid.validate(bad)
        with self.assertRaises(ValueError):
            hybrid.validate(dict(s,ppe_traces=["",""]))

    def test_context_controls(self):
        import context_report
        s=chart.archive("A04-03")
        b=chart.archive("A04-01B")
        hybrid.validate(b)
        self.assertEqual(s["offload"]["checks"],b["checks"])
        self.assertEqual(s["spu_checks"][-1],b["checks"][0]["digest"])
        self.assertNotEqual(s["spu_checks"],s["reference_checks"])
        context_report.verify_context(s)
        for k,rows in s["series"].items():
            for r in rows:
                for key,val in context_report.analyze(r).items():
                    self.assertAlmostEqual(r[key],val)
            self.assertEqual(s["stats"][k],report.aggregate(rows))
            if k!="spu6":
                self.assertEqual(s["comparison"][k],context_report.paired_rates(rows,s["series"]["spu6"]))
        bad=copy.deepcopy(s)
        bad["series"]["spu6"][1]["checks"][0]="bad"
        with self.assertRaises(ValueError):
            context_report.verify_context(bad)

    def test_archived_generation(self):
        s=chart.archive(LAST)
        for mode in ("cold","warm"):
            for name in hybrid.NAMES:
                key=f"PS3/{name}/{mode}"
                batch=s["series"][key]
                self.assertEqual(len(batch),5)
                self.assertEqual(report.aggregate(batch),s["stats"][key])
                for row in batch:
                    report.check_cache(row,mode)
                    report.check_metrics(row)
                    self.assertTrue(all(row["delta_"+k]==0 for k in hybrid.PAGING))
                    if mode=="warm":
                        self.assertEqual(row["major"],0)
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"plot.svg"
            chart.projection(*(chart.archive(name) for name in ("A03-04","A03-05C","A03-06")),target)
            ElementTree.parse(target)
            self.assertEqual(target.read_bytes(),(chart.BASE/"spu-02.svg").read_bytes())
            chart.generation(s,chart.archive("A04-01"),target)
            ElementTree.parse(target)
            self.assertEqual(target.read_bytes(),(chart.BASE/LAST/"generation.svg").read_bytes())


if __name__=="__main__":
    unittest.main()
