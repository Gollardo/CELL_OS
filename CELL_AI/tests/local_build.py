"""Exercise packaging and identity checks without Docker or external tools."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import local_build as lb


class LocalBuilder(unittest.TestCase):
    def setUp(self):
        self.binary=b"\x7fELF\x02\x02test"
        self.src={"qwen/main.c":b"main","layout.h":b"layout","model_index.h":b"model"}
        manifest=["gcc","as","spu","-mcpu=cell -mno-vsx -mbig-endian -mabi=elfv1 -DCELL_UPLINK "
                  "-ffp-contract=off -fno-fast-math -DCELL_PACKED=2",
                  lb.sha(self.binary)+"  stream",lb.PROGRAM+"  quick_image",lb.WORKER+"  image"]
        manifest.extend(lb.sha(v)+"  "+k for k,v in self.src.items())
        self.out={k:b"data" for k in lb.OUTPUT}
        self.out.update(stream=self.binary,test_quad=b"probe")
        self.out["test_quad.sha256"]=(lb.sha(b"probe")+"  test_quad").encode()
        self.out["stream.compiler"]="\n".join(manifest).encode()

    def test_artifacts(self):
        self.assertEqual(lb.extract(lb.package(self.out),self.src),self.out)
        for k,v in (("stream",b"ELF"),("stream.asm",b"\tlxvd2x v0,0,r5"),
                    ("stream.asm",b"\\n  stxvw4x vs10,r4,r3"),("stream.asm",b"  xscmpodp  cr0,vs1,vs2"),
                    ("test_quad",b"wrong"),("../stray",b"unwanted")):
            with self.subTest(key=k),self.assertRaises(ValueError):
                lb.extract(lb.package({**self.out,k:v}),self.src)

    def test_source_pins(self):
        with self.assertRaises(ValueError):
            lb.extract(lb.package(self.out),dict(self.src,**{"layout.h":b"other"}))
        for key in (b"-mcpu=cell",lb.PROGRAM.encode(),b"-mno-vsx"):
            change=self.out["stream.compiler"].replace(key,b"changed")
            with self.assertRaises(ValueError):
                lb.extract(lb.package({**self.out,"stream.compiler":change}),self.src)

    def test_invalid_destination(self):
        with patch.object(lb.sp,"check_output") as run:
            for phase,variant in (("../parent","packed-meter"),("q715","../path"),
                                  ("q715","packed-a;echo hi"),("q715","phase/abc")):
                with self.assertRaises(ValueError):
                    lb.build(phase,variant)
            run.assert_not_called()


if __name__=="__main__":
    unittest.main()
