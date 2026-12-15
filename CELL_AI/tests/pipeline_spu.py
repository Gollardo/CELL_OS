"""Cross-check A05 input bounds, archived controls and device routing offline."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"toolchain"))
import hybrid
import lab
import pipeline_chart as chart
import report
import spu


class Pipeline(unittest.TestCase):
    def test_device_address(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(lab.device_host(),"cell@cell-ai.local")
            for host in ("10.0.0.2","172.30.0.3","192.168.3.4"):
                os.environ["CELL_PS3_HOST"]=host
                self.assertEqual(lab.device_host(),"cell@"+host)
            for host in ("root@cell-ai.local","-F","8.8.8.8","127.0.0.1","172.32.0.1",""):
                os.environ["CELL_PS3_HOST"]=host
                with self.assertRaises(ValueError):
                    lab.device_host()

    def test_optional_temperature(self):
        src=(ROOT/"toolchain/device.sh").read_text()
        body=src[src.index("    local h label t"):src.index("\n}",src.index("    local h label t"))]
        body=body.replace("/sys/class/hwmon/","./")
        with tempfile.TemporaryDirectory() as d:
            hw=Path(d)/"hwmon2"
            hw.mkdir()
            (hw/"name").write_text("ps3sm\n")
            (hw/"temp1_label").write_text("CELL\n")
            (hw/"temp2_label").write_text("RSX\n")
            (hw/"temp2_input").write_text("")
            def snapshot():
                return subprocess.check_output(["bash","-euc","snapshot() {\n"+body+"\n}\nsnapshot"],cwd=d)
            self.assertEqual(snapshot(),b"")
            (hw/"temp1_input").write_text("62512\n")
            self.assertEqual(snapshot(),b"CELL_mC 62512\n")
            (hw/"name").write_text("other\n")
            self.assertEqual(snapshot(),b"")

    def test_local_store_and_tail(self):
        src=(ROOT/"experiments/spu/pipeline.inc").read_text()
        for reg,imm in [(35,4096),(37,0),(38,1),(39,1152),(40,20480),(41,1168),(42,4)]:
            self.assertIn(f"il      ${reg},{imm}\n",src)
        self.assertLess(src.index("brz     $5,compute"),src.rindex("fetch_pair"))
        self.assertIn("xori    $37,$37,1",src)
        self.assertIn("xori    $38,$38,3",src)
        # Exercise every possible last command, including a one-tile tail.
        for count in range(1,65):
            addr,tag,mask=4096,0,1
            for i in range(count):
                self.assertEqual(mask,1<<tag)
                self.assertEqual(addr,(4096,16384)[i%2])
                self.assertTrue(addr+1152+9344<=14592 or 14720<=addr)
                self.assertLessEqual(addr+1152+9344,256*1024)
                start=9216*(4000-count+i)
                self.assertLessEqual(start+9344,36864000+128)
                if i+1<count:
                    addr^=20480
                    tag^=1
                    mask^=3

    def test_rejected_runs(self):
        for uid,validate in [("A05-01",spu.analyze),("A05-02",hybrid.validate)]:
            s=report.read(chart.BASE/uid/"rejected.json")
            with self.assertRaisesRegex(ValueError,"paging"):
                validate(s)
            self.assertNotIn("stats",s)
        mixed=report.read(chart.BASE/"A05-03"/"rejected.json")
        self.assertEqual(len(mixed["records"]),40)
        self.assertNotIn("stats",mixed)
        with self.assertRaisesRegex(ValueError,"warm not confirmed"):
            report.check_cache(mixed["records"]["2-ref-warm"]["usage"],"warm")

    def test_counts_and_rolling_digest(self):
        head=chart.archive("A05-01B")
        self.assertEqual(head["stats"],spu.analyze(head))
        row=next(r for r in head["samples"] if r["backend"]=="spu6p64")
        self.assertEqual(row["commands"],63)
        row["commands"]+=1
        with self.assertRaises(ValueError):
            spu.analyze(head)
        check=chart.archive("A05-02B")
        hybrid.validate(check)
        for r in check["checks"]:
            r["digest"]="0"*16
        with self.assertRaisesRegex(ValueError,"projection changed"):
            hybrid.validate(check)

    def test_figure(self):
        runs=[chart.archive(k) for k in ("A05-01B","A05-02B","A05-03B","A05-04")]
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/"chart.svg"
            chart.draw(*runs,output)
            ElementTree.parse(output)
            self.assertEqual(output.read_bytes(),(chart.BASE/runs[2]["id"]/"pipeline.svg").read_bytes())
        runs[3]["series"]["spu6p"][0]["checks"][0]="invalid"
        with self.assertRaisesRegex(ValueError,"logit checks"):
            chart.validate(*runs)


if __name__=="__main__":
    unittest.main()
