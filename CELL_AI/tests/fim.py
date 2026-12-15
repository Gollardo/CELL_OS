"""Check structured infilling and exact reconstruction without executing model text."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import agent
import batch
import fim
import fim_cases as cases


class Tiny:
    def token_to_id(self,s):
        return dict(fim.MARKERS)[s]

    def encode(self,text,add_special_tokens=False):
        assert not add_special_tokens
        return SimpleNamespace(ids=[ord(c) for c in text])


class Infill(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(fim.encode(Tiny(),dict(before="x",after=" y")),
                         [151659,120,151661,32,121,151660])
        self.assertEqual(len(fim.encode(Tiny(),dict(before="x",after="z"*60))),64)

    def test_fail_closed(self):
        q=dict(before="x",after=" y")
        for change in (None,1,dict(task="raw"),dict(before=None),dict(before=""),
                       dict(after=" "),dict(after="a"*61),dict(before="<|im_start|>"),
                       dict(after="<|fim_middle|>"),dict(before="a<|"),dict(after="𠀀𠀂𠀃<|"),
                       dict(limit=True),dict(limit=2),dict(limit=0),dict(limit=1.0)):
            r={**q,**change} if isinstance(change,dict) else change
            with self.subTest(change=change),self.assertRaises(ValueError):
                fim.encode(Tiny(),r)
        with patch.object(Tiny,"token_to_id",return_value=42),self.assertRaises(ValueError):
            fim.encode(Tiny(),q)
        with patch.object(Tiny,"encode",return_value=SimpleNamespace(ids=[151643])),self.assertRaises(ValueError):
            fim.encode(Tiny(),q)

    def test_batches(self):
        def parse(requests):
            return batch.parse(json.dumps(requests),None,1,4,request_encoder=lambda r:fim.encode(Tiny(),r))
        q=dict(before="x",after=" y")
        self.assertEqual(parse([q]*4),[(fim.encode(Tiny(),q),1)]*4)
        for group in ([q]*5,[dict(task="hi")],[dict(before="x",after="x"*29)]*4,[q,None]):
            with self.assertRaises(ValueError):
                parse(group)
        with self.assertRaises(ValueError):
            batch.parse(json.dumps([q]),lambda _:[],1,1)

    def test_cli(self):
        for args in ([],["--prefix"],["--batch","--limit","2"],["--batch-wire","--limit","0"]):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--fim",*args]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()

    def test_no_answer_leaks(self):
        name=cases.records("name")
        ops=cases.records("operator")
        self.assertEqual(len(ops),12)
        self.assertEqual([r["code"] for r in name],[r["code"] for r in ops])
        for mode in cases.MODES:
            rows=cases.records(mode)
            self.assertEqual(len({r["code"] for r in rows}),12)
            self.assertEqual([q for g in cases.groups(mode) for q in g],[cases.request(t) for t in rows])
            for i,r in enumerate(rows):
                self.assertEqual(set(cases.request(r)),{"before","after","limit"})
                self.assertEqual(r["expected"],r["labels"][i%2])
                self.assertEqual(r["before"]+r["expected"]+r["after"],r["code"])
                self.assertEqual(r["labels"],rows[i^1]["labels"])
                self.assertNotEqual(r["expected"],rows[i^1]["expected"])
        with self.assertRaises(ValueError):
            cases.records("something else")


if __name__=="__main__":
    unittest.main()
