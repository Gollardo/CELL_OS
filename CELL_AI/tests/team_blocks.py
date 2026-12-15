"""Audit paging retries independently of the PS3 timing results."""
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"toolchain"))
import lab
import report
import spu
import team_blocks
from unittest.mock import patch


class RetryTest(unittest.TestCase):
    def test_rounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ("ppe","spu"):
                (root/(name+".vector")).write_bytes(name.encode())
            def make_round(base,n,change=0,major=0):
                for end,delta in [("start",0),("end",change)]:
                    (base/f"{n}.{end}").write_text(f"pswpin 0\npswpout {delta}\noom_kill 0\n")
                for name in ("ref","spu6b"):
                    for mode in ("cold","warm"):
                        p=base/f"{n}-{name}-{mode}"
                        p.mkdir()
                        report.write(p/"ppe.json",{"example":True})
                        hot=int(mode=="warm")
                        report.write(p/"usage.json",dict(major=major if hot else 465,
                            model_hot=100*hot,model_pages=100,tokenizer_hot=hot,tokenizer_pages=1))
                        (p/"before").write_text("pswpin 0\n")
                        (p/"after").write_text("pswpin 0\n")
            for n in range(1,6):
                make_round(root,n)
            for i in (1,2):
                bad=root/f"retry-{i}"
                bad.mkdir()
                make_round(bad,2,change=int(i==1),major=int(i==2))
            with patch.object(spu,"PPE",lab.sha(b"ppe")),patch.object(spu,"OUTPUT",lab.sha(b"spu")):
                data={}
                team_blocks.collect(root,("ref","spu6b"),False,data)
                self.assertEqual(len(data["blocks"]),7)
                self.assertEqual([x["round"] for x in data["blocks"] if not x["accepted"]],[2,2])
                self.assertEqual((root/"1-ref-warm/ppe.logits").read_bytes(),b"ppe")
                self.assertEqual((root/"4-spu6b-cold/ppe.logits").read_bytes(),b"spu")
                (root/"5.start").rename(root/"5.incomplete")
                with self.assertRaisesRegex(ValueError,"retry limit"):
                    team_blocks.collect(root,("ref","spu6b"),False,{})
                self.assertEqual(report.read(root/"rejected.json")["status"],"rejected")
                (root/"spu.vector").write_bytes(b"bad")
                with self.assertRaisesRegex(ValueError,"vector"):
                    team_blocks.collect(root,("ref","spu6b"),False,{})

    def test_cache_decision(self):
        src=(Path(__file__).resolve().parents[1]/"toolchain/device.sh").read_text()
        body=src[src.index("if ! awk -F '[:,]'"):].split("then fault=1; fi",1)[0]+"then fault=1; fi"
        import json
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            for mode,model,tok,major,retry in [
                    ("cold",0,0,465,False),("cold",32,0,466,True),
                    ("warm",14848,106,0,False),("warm",14848,105,0,True),("warm",14848,106,1,True)]:
                usage=dict(model_pages=14848,model_hot=model,tokenizer_pages=106,tokenizer_hot=tok,major=major)
                (Path(d)/"usage.json").write_text(json.dumps(usage,separators=(",",":"))+"\n")
                counters=dict(pswpin=1,pswpout=2,oom_kill=0)
                block=dict(before=counters,after=counters,records={mode:dict(usage=usage)})
                self.assertEqual(team_blocks.audit_block(block),retry)
                cmd='cache=$1; fault=0; '+body+'; echo "$fault"'
                self.assertEqual(int(subprocess.check_output(["bash","-euc",cmd,"test",mode],cwd=d)),int(retry))

    def test_oom_is_not_retried(self):
        with self.assertRaisesRegex(ValueError,"OOM"):
            team_blocks.audit_block(dict(before=dict(oom_kill=0),after=dict(oom_kill=1)))


if __name__=="__main__":
    unittest.main()
