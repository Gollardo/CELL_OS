"""Controller regressions, runnable offline on the Mac."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"toolchain"))
import lab
import context_report
import attention_chart
import ppe_chart
import report


class Accelerator(unittest.TestCase):
    def test_reject_whole_cache_series(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            for i in range(1,6):
                for mode in ("cold","warm"):
                    p=base/f"{i}-ref-{mode}"
                    p.mkdir()
                    n=int(mode=="warm")
                    report.write(p/"usage.json",dict(model_pages=10,model_hot=n*10,
                                                      tokenizer_pages=2,tokenizer_hot=n*2))
                    report.write(p/"ppe.json",{"test":i})
                    for key in ("before","after"):
                        (p/key).write_text("oom_kill 0\n")
            report.verify_residency(base,["ref"],{})
            self.assertFalse((base/"rejected.json").exists())
            for key,field in [("2-ref-cold","model_hot"),("4-ref-warm","tokenizer_hot")]:
                path=base/key/"usage.json"
                report.write(path,dict(report.read(path),**{field:1}))
            with self.assertRaises(ValueError):
                report.verify_residency(base,["ref"],{"id":"mixed"})
            data=report.read(base/"rejected.json")
            for key in ["2-ref-cold","4-ref-warm"]:
                self.assertIn(key,data["reason"])
            self.assertEqual(len(data["records"]),10)
            self.assertNotIn("stats",data)

    def test_classifier_chart(self):
        import classifier_chart
        base = attention_chart.BASE/"A02-11B"
        long = attention_chart.BASE/"A02-11BL"
        if not (long/"summary.json").exists():
            self.skipTest("requires PS3 comparison")
        short,full = (report.read(d/"summary.json") for d in (base,long))
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)/"paired.svg"
            classifier_chart.render(short,full,target)
            ET.parse(target)
            self.assertEqual(target.read_bytes(),(base/"classifier.svg").read_bytes())
            with self.assertRaises(ValueError):
                classifier_chart.render(short,dict(full,inputs=[]),target)
            with self.assertRaises(ValueError):
                classifier_chart.render(dict(short,traces={"class8":"wrong"}),full,target)

    def test_stats(self):
        s=report.stats([1,1,1,3,7])
        self.assertEqual((s["median"],s["spread"],s["min"],s["max"]),(1,6,1,7))
        for bad in ([],[float("inf")],[0,float("nan")]):
            with self.assertRaises(ValueError):
                report.stats(bad)

    def test_context_windows(self):
        def replay(times):
            return context_report.analyze(dict(maxrss_kib=64000,forward_s=times))
        row=replay([1]*128+[2]*128)
        self.assertAlmostEqual(row["positions_s"],2/3)
        self.assertEqual(row["window_1"],1)
        self.assertEqual(row["window_4"],0.5)
        self.assertEqual(row["last_over_first"],0.5)
        for times in ([1]*255,[1]*255+[0],[float("inf")]*256):
            with self.assertRaises(ValueError):
                replay(times)

    def test_paired_context_rates(self):
        def replay(time):
            return context_report.analyze(dict(maxrss_kib=64000,forward_s=[time]*256))
        previous=[replay(t) for t in (1,1,1,1,1)]
        current=[replay(t) for t in (0.5,2,1,0.5,0.5)]
        pairs=context_report.paired_rates(previous,current)
        self.assertEqual(len(pairs),5)
        for values in pairs.values():
            self.assertEqual(values["paired_ratios"],[2,0.5,1,2,2])
            self.assertEqual((values["wins"],values["ties"]),(3,1))
            self.assertTrue(values["ranges_overlap"])
        with self.assertRaises(ValueError):
            context_report.paired_rates(previous,current[:-1])

    def test_archived_profile(self):
        base=attention_chart.BASE/"A02-08B"
        if not (base/"summary.json").exists():
            self.skipTest("requires PS3 profile archive")
        data=report.read(base/"summary.json")
        profile=context_report.profile_windows(data["series"]["stages"])
        for src,ref in zip(profile["windows"],data["profile"]["windows"]):
            for name in src:
                self.assertAlmostEqual(src[name]["median"],ref[name]["median"],places=8)
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"profile.svg"
            attention_chart.draw(data,target)
            ET.parse(target)
            self.assertEqual(target.read_bytes(),(base/"attention.svg").read_bytes())
            with self.assertRaises(ValueError):
                attention_chart.draw(dict(data,trace256="mismatch"),target)

    def test_context_rejects_mixed_conditions(self):
        with tempfile.TemporaryDirectory() as d, patch.object(report,"metadata",return_value={}), patch("builtins.print"):
            folder=Path(d)
            dest=folder/"long"
            dest.mkdir()
            snap="oom_kill 0\npswpin 1\npswpout 2\n"
            checks="1122334455667788\n"*4
            (folder/"replay.checks").write_text(checks)
            for name in ("before","after","controller.txt","host.txt"):
                (dest/name).write_text(snap)
            usage=dict(major=0,model_pages=10,model_hot=10,tokenizer_pages=2,tokenizer_hot=2)
            for i in range(1,6):
                path=dest/f"{i}-ref-warm"
                path.mkdir()
                (path/"ppe.json").write_text(json.dumps(dict(maxrss_kib=64000,forward_s=[0.1]*256)))
                (path/"usage.json").write_text(json.dumps(usage))
                (path/"ppe.logits").write_text(checks)
                for name in ("before","after"):
                    (path/name).write_text(snap)
            context_report.collect(folder,dest,["ref"])
            self.assertEqual(report.read(dest/"summary.json")["stats"]["ref"]["positions_s"]["n"],5)
            for name,value in (("after",snap.replace("pswpout 2","pswpout 3")),
                               ("usage.json",json.dumps(dict(usage,major=1))),
                               ("usage.json",json.dumps(dict(usage,model_hot=9))),
                               ("ppe.logits","0"*16+"\n")):
                good=(path/name).read_text()
                (path/name).write_text(value)
                with self.assertRaises(ValueError):
                    context_report.collect(folder,dest,["ref"])
                rejected=report.read(dest/"rejected.json")
                self.assertEqual(rejected["status"],"rejected")
                self.assertIn("5-ref-warm",rejected["reason"])
                self.assertEqual(len(rejected["series"]["ref"]),5)
                self.assertNotIn("stats",rejected)
                (path/name).write_text(good)

    def test_ppe_chart(self):
        if not (ppe_chart.ROOT/"ppe-02.svg").is_file():
            self.skipTest("requires archived PS3 results")
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"chart.svg"
            ppe_chart.draw(ppe_chart.ROOT,target)
            ET.parse(target)
            self.assertEqual(target.read_bytes(),(ppe_chart.ROOT/"ppe-02.svg").read_bytes())

    def test_window_probe(self):
        def window(n):
            return dict(positions=64,**{s:dict(s=(n if s=="scores" else 1)*0.064,calls=c*64)
                                         for s,c in context_report.CALLS.items()})
        row=dict(windows=[window(i) for i in range(1,5)],
                 forward_s=[(6+i//64)*0.001 for i in range(256)])
        profile=context_report.profile_windows([row]*5)
        self.assertAlmostEqual(profile["last_minus_first"]["attention"]["median"],3)
        self.assertEqual(profile["windows"][0]["gemv"]["median"],2)
        row["windows"][1]["values"]["calls"]-=1
        with self.assertRaises(ValueError):
            context_report.window_timings(row)
        row["windows"][1]=window(3)
        with self.assertRaises(ValueError):
            context_report.window_timings(row)

    def test_paired_decode(self):
        def rows(*values):
            return [dict(decode_tps=x) for x in values]
        a=rows(4,5,6,7,8)
        b=rows(8,10,6,14,4)
        pair=report.paired_decode(a,b)
        self.assertEqual(pair["ratios"],[2,2,1,2,0.5])
        self.assertEqual((pair["wins"],pair["ties"],pair["stats"]["median"]),(3,1,2))
        self.assertTrue(pair["ranges_overlap"])
        self.assertFalse(report.paired_decode(a,rows(9,10,11,12,13))["ranges_overlap"])
        with self.assertRaises(ValueError):
            report.paired_decode(a,b[:-1])

    def test_cache(self):
        for hot,mode in ((0,"cold"),(10,"warm")):
            usage=dict(model_hot=hot,model_pages=10,tokenizer_hot=hot,tokenizer_pages=10)
            report.check_cache(usage,mode)
            for name in ("model_hot","tokenizer_hot"):
                with self.assertRaises(ValueError):
                    report.check_cache(dict(usage,**{name:1}),mode)

    def test_history(self):
        for file in report.HISTORY.glob("*.json"):
            r=report.read(file)
            report.check_metrics(r)
            for changed in [dict(ids=r["ids"][:-1]),dict(prefill_tps=0),
                            dict(nonfinite=1),dict(decode_tps=999),dict(seed=41)]:
                with self.assertRaises(ValueError):
                    report.check_metrics(dict(r,**changed))

    def test_svg(self):
        rows=[dict(decode_tps=4*n,maxrss_kib=64000,spus=n) for n in (1,2,4)]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"chart.svg"
            report.plot(p,{"A & B":rows})
            ET.parse(p)
            self.assertIn("4 SPU",p.read_text())
            self.assertNotIn("3 SPU",p.read_text())
            report.plot(p,{"PPE":[report.read(report.HISTORY/"run1.json")]})
            self.assertNotIn("SPU",p.read_text())

    def test_missing_stage(self):
        with self.assertRaises(ValueError):
            report.profile(dict(calls=68,stages_s={"classifier":1}))

    def test_generate(self):
        if not (ROOT/"build/llama2.c/run.c").exists():
            self.skipTest("requires pinned input")
        for kind in ("ref","profile","rows4","smt","qkv","vmx","prefetch","stages","values","scores","class8"):
            subprocess.run([sys.executable,"toolchain/generate.py",kind],cwd=ROOT,check=True)
            generated=(ROOT/"build/accel"/kind/"run.c").read_text()
            self.assertEqual("rows4.h" in generated,kind=="rows4")
            self.assertEqual("smt.h" in generated,kind=="smt")
            self.assertEqual("matmul_qkv(" in generated,kind in ("qkv","vmx","prefetch","stages","values","scores","class8"))
            self.assertEqual("matmul(s->q," in generated,kind not in ("qkv","vmx","prefetch","stages","values","scores","class8"))
            self.assertEqual("#define CELL_VMX" in generated,kind in ("vmx","prefetch","stages","values","scores","class8"))
            self.assertEqual("#define CELL_PREFETCH" in generated,kind=="prefetch")
            self.assertEqual("weighted_values(" in generated,kind in ("values","scores","class8"))
            self.assertEqual("xb[i] += a * v[i]" in generated,kind not in ("values","scores","class8"))
            self.assertEqual("scores4(" in generated,kind in ("scores","class8"))
            self.assertEqual("score += q[i] * k[i]" in generated,kind not in ("scores","class8"))
            self.assertEqual("classifier8(s->logits" in generated,kind=="class8")
            self.assertEqual("matmul(s->logits" in generated,kind!="class8")
            if kind=="stages":
                self.assertEqual(generated.count("stage_tick("),13)
                self.assertIn("stage_tick(VALUES);",generated)
            if kind=="profile":
                for slot in range(12):
                    self.assertIn(f"tick({slot});",generated)

    def test_device_is_opt_in(self):
        with patch.object(lab,"device") as device, patch.object(sys,"argv",["lab","baseline","x","--run","a"]):
            with self.assertRaises(SystemExit),patch.object(sys,"stderr"):
                lab.main()
            device.assert_not_called()

    def test_micro(self):
        shapes=[(o,t,size,c) for t in (1,2) for o,size,c in
                [("scalar",256,0),("vmx",256,0),("read",16777216,0),("gemv",36864000,288)]]
        shapes.extend([("chase",1,k,0) for k in (16384,262144,16777216)])
        shapes.extend([("read",1,k,0) for k in (16384,262144)])
        shapes.extend([("gemv",1,k*288*4,288) for k in (8,288,768,4096)])
        shapes.append(("gemv",1,768*288*4,768))
        rows=[dict(op=op,threads=t,bytes=size,cols=c,sample=i,check=42,value=4.)
              for op,t,size,c in shapes for i in range(1,6)]
        self.assertEqual(report.micro(rows)[1]["vmx/1"]["gemv_estimate_gflops"],2.)
        with self.assertRaises(ValueError):
            report.micro(rows[:-1])

    def test_aggregate_device(self):
        ref=ROOT/"build/reference"
        target=ROOT/"build/hdd/ppe"
        if not ref.with_suffix(".json").exists() or not target.with_suffix(".json").exists():
            self.skipTest("needs local first-run fixtures")
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            dest=folder/"test"
            dest.mkdir()
            for f in ("compiler.txt","manifest.sha256","ref-256.sha","test/ref.sha","test/host.txt"):
                (folder/f).write_text("fixture")
            (folder/"source.json").write_text("{}")
            for ext in (".json",".logits",".txt"):
                (folder/("reference"+ext)).write_bytes(ref.with_suffix(ext).read_bytes())
            for i in range(1,6):
                for cache in ("cold","warm"):
                    p=dest/f"{i}-ref-{cache}"
                    p.mkdir()
                    for ext in (".json",".logits",".txt"):
                        (p/("ppe"+ext)).write_bytes(target.with_suffix(ext).read_bytes())
                    for f in ("before","after"):
                        (p/f).write_text("oom_kill 0\npswpin 0\npswpout 0\n")
                    hot=0 if cache=="cold" else 10
                    (p/"usage.json").write_text(json.dumps(dict(model_hot=hot,model_pages=10,
                                                   tokenizer_hot=hot,tokenizer_pages=10)))
            with patch("builtins.print"):
                report.summarize(folder,dest,["ref"])
                self.assertEqual(len(report.read(dest/"summary.json")["stats"]),2)
                (dest/"1-ref-cold/after").write_text("oom_kill 1\npswpin 0\npswpout 0\n")
                with self.assertRaises(ValueError):
                    report.summarize(folder,dest,["ref"])


if __name__=="__main__":
    unittest.main()
