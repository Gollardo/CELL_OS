"""Test the batch wire protocol with synthetic rows, without a PS3."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import agent
import batch
import batch_cases as cases


class Batches(unittest.TestCase):
    def test_wire(self):
        group=batch.parse('[{"task":"hi","limit":2},{"task":"test","limit":3}]',
                          lambda x:[len(x),7],5,5)
        self.assertEqual(batch.pack(group),b"2 2 2 2 7 2 3 4 7\n")

    def test_limits(self):
        for req in ([],{},[{"task":"a"}]*5,[{"task":"a","limit":3}]*2,
                    [{"task":4}],[{"task":"a","limit":True}],[{"task":"a","limit":0}]):
            with self.assertRaises(ValueError):
                batch.parse(json.dumps(req),lambda _: [99],5,5)
        for ids in ([],[151936],[-1],[1]*65,[True],[1]*33):
            with self.assertRaises(ValueError):
                batch.parse(json.dumps([{"task":"t"}]*4),lambda _:ids,5,8)

    def test_compaction(self):
        def replay(kind=None):
            events=[]
            for step,(lanes,ids,used) in enumerate((([0,1,2],[9,151643,6],3),
                                                     ([0,2],[151645,7],5),([2],[8],6))):
                events.extend([dict(step=step,task=0,prompt=8,lanes=lanes,ids=ids,bytes=0,replay=0,
                                    seconds=2.,positions=8 if not step else len(lanes),
                                    lengths=[3,3,2],limits=[3,2,3]),
                               dict(event="account",reason="ok",steps=used)])
            events.append(dict(event="task",steps=6,reason="ok",hdd_read=0,hdd_write=7))
            if kind:
                i,key,value=kind
                events[i][key]=value
            with patch.object(batch,"match_recycle",return_value=True):
                return batch.execute([([2]*n,m) for n,m in zip([3,3,2],[3,2,3])],
                                     0,0,8,lambda b:None,iter(events).__next__,list)
        reply=replay()
        self.assertEqual([x["text"] for x in reply["answers"]],[[9,151645],[151643],[6,7,8]])
        self.assertEqual([x["computed_s"] for x in reply["answers"]],[4,2,6])
        self.assertEqual(reply["remaining"],2)
        for kind in ((0,"ids",[1,-2,3]),(2,"lanes",[0,1]),(2,"positions",3),(4,"seconds",float("nan")),
                     (1,"steps",2),(4,"lengths",[4,2,2]),(0,"limits",[4,1,3]),(-1,"steps",7)):
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                replay(kind)

    def test_trace(self):
        a,b=b"A"*607744,b"B"*86016
        c,d=b"C"*607744,b"D"*86016
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            packet=io.BytesIO(a+b+c+d+b"end")
            batch.receive(packet,path,2)
            self.assertEqual((path/"steps.logits").read_bytes(),a+c)
            self.assertEqual((path/"steps.hidden").read_bytes(),b+d)
            self.assertEqual(packet.read(),b"end")
            batch.receive(io.BytesIO(a+b),path,1)
            self.assertEqual((path/"steps.logits").read_bytes(),a+c+a)
            for raw,count in ((b"",0),(a,1),(a+b,2),(a+b,5)):
                with self.assertRaises(ValueError):
                    batch.receive(io.BytesIO(raw),path,count)

    def test_mode(self):
        for extra in (["--meter"],["--recycle-mib","2"],["--warm-probe"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--batch",*extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_cases(self):
        for name in cases.cases():
            groups=cases.groups(name)
            self.assertLessEqual(cases.budget(name),24)
            for batch_spec in groups:
                self.assertLessEqual(sum(cases.LENGTHS[s][i] for s,i,_ in batch_spec),128)
                self.assertTrue(1<=len(batch_spec)<=4)
        self.assertEqual([len(g) for g in cases.groups("width0")],[1,2,3,4])


if __name__=="__main__":
    unittest.main()
