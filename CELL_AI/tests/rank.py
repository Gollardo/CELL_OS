"""Protocol tests. No weights, SSH or code execution."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import agent
import batch
import fim
import rank


class Tiny:
    def token_to_id(self,s):
        return dict(fim.MARKERS)[s]

    def encode(self,text,add_special_tokens=False):
        assert not add_special_tokens
        return SimpleNamespace(ids=[ord(c) for c in text])

    def decode(self,ids):
        return "".join(map(chr,ids))


class Ranking(unittest.TestCase):
    def setUp(self):
        self.group=[([1,2],[7,4]),([3],[1,4,7])]
        self.row=dict(task=0,step=0,lengths=[2,1],limits=[1,1],lanes=[0,1],prompt=3,
                      positions=3,bytes=0,replay=0,seconds=1.5,ids=[4,7],selected=1,
                      counts=[2,3],candidate_ids=[7,4,1,4,7],unique_rows=3,copied_rows=3,
                      full_ids=[-1,-1],ties=[1,0],
                      score_bits=[0x3f800000]*2+[0xbf800000,0x80000000,0x3fc00000])

    def test_schedule(self):
        for mode,order in zip(rank.MODES,["111111","000000","010101","101010"]):
            self.assertEqual("".join(str(rank.selected(mode,i)) for i in range(6)),order)
        for args in (("x",0),("full",0.0),("paired",-1)):
            with self.assertRaises(ValueError):
                rank.selected(*args)

    def test_input(self):
        tok=Tiny()
        def parse(q,n=4):
            return rank.parse(json.dumps(q),tok,lambda s:[ord(c) for c in s],n)
        item=dict(task="ok",choices=["a","b"])
        self.assertEqual(parse([item]*4),[([111,107],[97,98])]*4)
        self.assertEqual(rank.pack(self.group,1),b"2 1 2 1 1 2 2 7 4 1 1 3 3 1 4 7\n")
        for labels in (True,None,"xy",[],["a"],[3,"a"],["a","a"],["a","<|x|>"],
                       ["a"," "],["a","bb"],["a",chr(151643)],list(map(chr,range(40,73)))):
            with self.subTest(labels=labels),self.assertRaises(ValueError):
                parse([dict(item,choices=labels)])
        with patch.object(tok,"decode",return_value="bad"),self.assertRaises(ValueError):
            parse([item])
        for bad in ([item]*5,[],[item,False],[dict(item,limit=True)],[dict(item,limit=2)],
                    [dict(item,answer="a")],[dict(item,task="x"*33)]*4):
            with self.assertRaises(ValueError):
                parse(bad)
        with self.assertRaises(ValueError):
            parse([item]*4,3)
        f=dict(before="x",after="z",choices=["+","-"])
        self.assertEqual(rank.parse(json.dumps([f]),tok,None,1,lambda q:fim.encode(tok,q)),
                         [([151659,120,151661,122,151660],[43,45])])

    @patch.object(batch,"match_recycle",return_value=True)
    def test_results(self,_):
        expect=[(None,[1.,1.]),(7,[-1.,-0.,1.5])]
        self.assertEqual(rank.validate(self.group,1,self.row,0),expect)
        dense=dict(self.row,selected=0,copied_rows=151936,full_ids=[42,7])
        self.assertEqual(rank.validate(self.group,0,dense,0),expect)
        with self.assertRaises(ValueError):
            rank.validate(self.group,0,dict(dense,full_ids=[1,4]),0)
        called=[]
        def run(status):
            marks=[self.row]+[dict(event=name,steps=2,reason=status,hdd_read=0,hdd_write=0)
                              for name in ("account","task")]
            return rank.execute(self.group,"selected",0,0,4,called.append,
                                iter(marks).__next__,lambda ids:str(ids[0]),called.append)
        reply=run("ok")
        self.assertEqual(called,[rank.pack(self.group,1),2])
        self.assertEqual(reply["answers"],[dict(text=None,finish="tie",scores=[1.,1.],margin=0.),
                                           dict(text="7",finish="choice",scores=[-1.,-0.,1.5],margin=1.5)])
        self.assertEqual(reply["remaining"],2)
        with self.assertRaises(ValueError):
            run("abort")

    @patch.object(batch,"match_recycle",return_value=True)
    def test_corruption(self,_):
        for val in (True,2**32,-1,0x7f800000,0xff800000,0x7fc00000):
            with self.assertRaises(ValueError):
                rank.score(val)
        for bad in (dict(ids=[7,7]),dict(ids=[4,1]),dict(ties=[0,0]),dict(counts=[3,2]),
                    dict(score_bits=[0]*4),dict(score_bits=[0,0,0,0,0x7fc00000]),
                    dict(selected=0),dict(selected=True),dict(full_ids=[-1,4]),dict(full_ids=[]),
                    dict(unique_rows=5),dict(copied_rows=4),dict(candidate_ids=[4,7,1,4,7]),
                    dict(lengths=[1,2]),dict(lanes=[1,0])):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                rank.validate(self.group,1,dict(self.row,**bad),0)

    def test_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            data=b"X"*(4*24*896*4)
            buf=io.BytesIO(data+b"stop")
            rank.receive(buf,root,1)
            rank.receive(buf,root,3)
            self.assertEqual(buf.read(),b"stop")
            for n in (False,0,2,5):
                with self.assertRaises(ValueError):
                    rank.receive(buf,root,n)
            self.assertEqual([p.name for p in root.iterdir()],["steps.hidden"])
            self.assertEqual((root/"steps.hidden").read_bytes(),data)

    def test_cli(self):
        for args in (["--prefix"],["--batch"],["--batch-wire"],["--limit","2"],["--meter"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--rank","full",*args]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()


if __name__=="__main__":
    unittest.main()
