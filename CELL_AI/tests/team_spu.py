"""Replay the accepted PS3 measurements and test failure cases without a console."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"toolchain"))
import hybrid
import report
import spu
import team_chart as chart

IDS=("A05-05","A05-06","A05-07","A05-08B","A05-11B","A05-12")


class Scheduling(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"),"host compiler required")
    def test_mailboxes(self):
        with tempfile.TemporaryDirectory() as d:
            binary=Path(d)/"schedule"
            subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","-Wno-unused-function",
                            str(ROOT/"tests/schedule.c"),"-o",str(binary)],check=True)
            subprocess.run([str(binary)],check=True)

    def test_projection(self):
        s=chart.archive(IDS[0])
        self.assertEqual(len(s["samples"]),384)
        self.assertEqual(spu.analyze(s),s["stats"])
        r=next(r for r in s["samples"] if r["backend"]=="spu6w3")
        for key,bad in (("mask",31),("echo_ns",0),("commands",19),("counts",[667]*6)):
            old=r[key]
            r[key]=bad
            with self.assertRaises(ValueError):
                spu.analyze(s)
            r[key]=old
        with self.assertRaises(ValueError):
            spu.analyze(dict(s,samples=s["samples"][1:]))

    def test_shadow(self):
        a,b=[chart.archive(k) for k in IDS[1:3]]
        hybrid.validate(a)
        hybrid.validate(b)
        self.assertEqual(a["checks"],b["checks"])
        self.assertEqual(a["hashes"]["quick.asm"],b["hashes"]["quick.asm"])
        for r in b["checks"]:
            r["digest"]="0"*16
        with self.assertRaisesRegex(ValueError,"projection changed"):
            hybrid.validate(b)

    def test_startup(self):
        bad=report.read(chart.BASE/"A05-08"/"rejected.json")
        self.assertTrue(bad["series"]["PS3/spu6p/warm"][17]["delta_pswpout"])
        self.assertNotIn("stats",bad)
        s=chart.archive(IDS[3])
        chart.check_generation(s,True)
        rows=s["series"]["PS3/spu6q/warm"]
        with self.assertRaises(ValueError):
            chart.pairs(rows,rows[1:],"ttft_s")
        rows[0]["ids"][0]+=1
        with self.assertRaisesRegex(ValueError,"different ids"):
            chart.check_generation(s,True)

    def test_rejected_batches(self):
        gen=report.read(chart.BASE/"A05-09"/"rejected.json")
        ctx=report.read(chart.BASE/"A05-10"/"rejected.json")
        for s in (gen,ctx):
            self.assertEqual(s["status"],"rejected")
            self.assertNotIn("stats",s)
        self.assertEqual(sum(map(len,gen["series"].values())),50)
        self.assertEqual(sum(map(len,ctx["series"].values())),25)
        self.assertTrue(gen["series"]["PS3/ref/warm"][3]["major"])
        self.assertGreater(gen["series"]["PS3/spu6p/warm"][4]["delta_pswpout"],0)
        with self.assertRaisesRegex(ValueError,"paging"):
            chart.context_report.verify_context(ctx)

    def test_repeated_series(self):
        for uid in ("A05-09B","A05-10B"):
            s=report.read(chart.BASE/uid/"rejected.json")
            self.assertEqual(s["status"],"rejected")
            self.assertNotIn("stats",s)
        runs=[chart.archive(k) for k in IDS]
        runs[4]["blocks"][-1]["after"]["pswpout"]+=1
        with self.assertRaisesRegex(ValueError,"wrong block decision"):
            chart.validate(*runs)

    def test_partial_cold_cache(self):
        r=report.read(chart.BASE/"A05-11"/"rejected.json")
        self.assertEqual(len(r["records"]),50)
        self.assertNotIn("stats",r)
        with self.assertRaisesRegex(ValueError,"cold not confirmed"):
            report.check_cache(r["records"]["1-spu6b-cold"]["usage"],"cold")

    def test_archives(self):
        runs=[chart.archive(k) for k in IDS]
        folder=chart.BASE/IDS[4]
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"team.svg"
            summary=chart.draw(*runs,path)
            ElementTree.parse(path)
            self.assertEqual(path.read_bytes(),(folder/"team.svg").read_bytes())
            self.assertEqual(summary,report.read(folder/"pairs.json"))
        runs[-1]["series"]["spu6b"][1]["checks"][0]="bad"
        with self.assertRaisesRegex(ValueError,"logit checks"):
            chart.validate(*runs)

    def test_mixed_builds(self):
        runs=[chart.archive(k) for k in IDS]
        runs[-2]["quick"]["hashes"]["controller"]="invalid"
        with self.assertRaisesRegex(ValueError,"different validation"):
            chart.validate(*runs)


if __name__=="__main__":
    unittest.main()
