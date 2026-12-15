"""Audit the measured device traffic and the reproducible local build."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import audit
import local_build as lb
import vram_audit as qa
import vram_graph as graph
import vram_probe as probe


class VRAM(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=qa.ARCHIVE/"Q08-02"
        cls.data=audit.read(cls.base/"summary.json")

    def test_summary(self):
        actual=qa.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        self.assertEqual(actual["checked_bytes"],320<<20)
        self.assertEqual(actual["outer_read"],60<<10)
        self.assertEqual(actual["outer_write"],32<<10)
        for k,r in actual["modes"].items():
            self.assertEqual(r["misses"]["n"],5)
            self.assertEqual(r["misses"]["median"],261 if k=="strided" else 66)
        self.assertGreater(actual["modes"]["linear"]["mib_s"]["min"],actual["modes"]["strided"]["mib_s"]["max"])

    def test_mutations(self):
        for i,k,v in ((1,"before",1),(3,"after",4095),(7,"verified",0),(9,"mode",2),
                      (5,"misses",0),(1,"hits",9999),(7,"read",0),(3,"swapout",32),
                      (1,"seconds",float("inf")),(9,"pageout",float("nan")),
                      (11,"round",0),(12,"cell_mC",70000),(8,"min_available_kib",1),
                      (14,"task_read",0),(12,"steps",99),(-2,"pswpin",0),(-1,"read",8<<20)):
            d=copy.deepcopy(self.data)
            d["events"][i][k]=v
            with self.subTest(key=k),self.assertRaises(ValueError):
                qa.analyze(d)

    def test_build(self):
        files={"vram_probe.c":b"example"}
        blob=b"\x7fELF\x02\x02chip"
        h=lb.sha(blob)
        manifest=["cc","as",probe.FLAGS,h+"  probe",lb.sha(b"example")+"  vram_probe.c"]
        result={"probe":blob,"probe.elf":b"PowerPC64 big endian abiv1","probe.asm":b"asm",
                "compiler.txt":"\n".join(manifest).encode()}
        self.assertEqual(probe.verify(result,files),h)
        for k,v in (("probe",blob+b"other"),("probe.elf",b"ELF"),("probe.asm",b"\tlxvd2x v0,0,r5"),
                    ("compiler.txt",result["compiler.txt"].replace(b"no-vsx",b"vsx"))):
            with self.subTest(key=k),self.assertRaises(ValueError):
                probe.verify({**result,k:v},files)
        with self.assertRaises(ValueError):
            probe.verify(result,{"vram_probe.c":b"bad"})

    def test_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"vram.svg"
            graph.draw(self.data,f)
            ElementTree.parse(f)
            self.assertEqual(f.read_bytes(),(self.base/"vram.svg").read_bytes())
            altered=copy.deepcopy(self.data)
            altered["summary"]["outer_read"]=0
            with self.assertRaises(ValueError):
                graph.draw(altered,f)


if __name__=="__main__":
    unittest.main()
