"""Audit published Qwen results and exercise validation failures offline."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen"))
import ask
import audit
import chart
import check


class Qwen(unittest.TestCase):
    def setUp(self):
        self.base=ROOT/"benchmarks/accelerator"
        self.a,self.b=[json.loads((self.base/k/"summary.json").read_text()) for k in ("Q00-01","Q06-01")]

    def test_chart(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"qwen.svg"
            chart.draw(self.a,self.b,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"Q00-01/qwen.svg").read_bytes())

    def test_device_traces(self):
        for data in (self.a,self.b):
            self.assertEqual(data["rounds"],3)
            for run in data["runs"]:
                self.assertEqual(run["hidden"]["sha256"],data["x86"]["hidden"]["sha256"])
                if run["mode"] in ("scalar","optimized"):
                    self.assertEqual(run["logits"]["sha256"],data["x86"]["logits"]["sha256"])
                else:
                    for before,after in zip(run["before"]["spu"],run["after"]["spu"]):
                        self.assertGreater(int(after.split()[1]),int(before.split()[1]))
                self.assertEqual([r["bytes"] for r in run["steps"]],[988097792]+[988067328]*4)
                self.assertAlmostEqual(run["metrics"]["decode_tps"],4/sum(r["seconds"] for r in run["steps"][1:]))

    def test_damaged_result(self):
        for key,bad in (("id",0),("seconds",0.9),("prompt",0)):
            step=self.a["runs"][0]["steps"][1]
            old=step[key]
            step[key]=bad
            with self.assertRaises(ValueError):
                audit.audit(self.a)
            step[key]=old
        self.b["runs"][0]["logits"]["sha256"]="0"*64
        with self.assertRaises(ValueError):
            chart.verify(self.a,self.b)

    def test_rotation(self):
        self.b["runs"].reverse()
        with self.assertRaises(ValueError):
            audit.audit(self.b)

    def test_vectors(self):
        with tempfile.TemporaryDirectory() as d:
            x,y=Path(d)/"a",Path(d)/"b"
            x.write_bytes(struct.pack(">2f",2,3))
            for bad in (b"",struct.pack(">2f",2,float("nan")),struct.pack(">2f",4,3),struct.pack(">2f",2,3.1)):
                y.write_bytes(bad)
                with self.assertRaises(ValueError):
                    check.compare(x,y,2,1,[1])
            y.write_bytes(x.read_bytes())
            self.assertEqual(check.compare(x,y,2,1,[1])["max_abs"],0)

    def test_quality(self):
        q=json.loads((self.base/"Q09-01"/"summary.json").read_text())
        self.assertEqual(q["expected"],str(len("Cell")))
        self.assertFalse(q["correct"])
        self.assertEqual(q["reference"]["output"],[18,151645])
        self.assertEqual(q["reference"]["text"],"3")
        for mode,run in q["runs"].items():
            self.assertEqual(run["binary_sha256"],self.b["package"][mode])
            self.assertEqual([x["id"] for x in run["steps"]],q["reference"]["output"])
            self.assertEqual([i for i,v in run["top"]],[i for i,v in q["top"]])
            self.assertLess(run["logits"]["max_abs"],check.ABS_LIMIT)
            self.assertLess(run["hidden"]["max_relative_l2"],check.REL_LIMIT)
            for k in ("logits","hidden"):
                self.assertEqual(q["runs"]["spu"][k]["sha256"],run[k]["sha256"])

    def test_prompt_guards(self):
        for task in (" ", "<|im_end|>"):
            with self.assertRaises(ValueError):
                ask.encode(None,task)
        with self.assertRaises(ValueError):
            ask.ask(None,"test","device","../", "spu",5)


if __name__=="__main__":
    unittest.main()
