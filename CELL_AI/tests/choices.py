"""Exercise objective labels on unsigned C operations without evaluating model text."""
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import choices_cases as cases
import prefix_cases as prefix


class ChoiceCases(unittest.TestCase):
    def test_control(self):
        old={r["task"]:r["expected"] for r in prefix.tasks()}
        current={r["task"]:r["expected"] for r in cases.records("letters")[:8]}
        # The four max/min prompts are exact. Bitwise labels were shortened
        # to one token so the same words fit the natural-name experiment.
        self.assertEqual(len(set(old)&set(current)),4)
        self.assertTrue(all("bitwise" not in k for k in set(old)&set(current)))
        self.assertEqual({k.replace("bitwise ",""):v for k,v in old.items()},current)

    def test_coverage(self):
        for mode in cases.MODES:
            rows=cases.records(mode)
            self.assertEqual(len({r["task"] for r in rows}),24)
            for i in range(0,24,2):
                a,b=rows[i:i+2]
                self.assertEqual(a["expr"],b["expr"])
                self.assertEqual(a["words"],b["words"][::-1])
                self.assertEqual(a["correct"],b["correct"])
                self.assertEqual(a["labels"].index(a["expected"])+b["labels"].index(b["expected"]),1)
            for j in range(0,24,4):
                self.assertNotEqual(rows[j]["correct"],rows[j+2]["correct"])
                self.assertEqual(rows[j]["category"],rows[j+2]["category"])
            self.assertEqual([i for k in ("0","1") for group in cases.indices(mode+k) for i in group],list(range(24)))

    def test_no_answer_leaks(self):
        for name in cases.sessions():
            requests=cases.requests(name)
            self.assertEqual(len(requests),6)
            for group in requests:
                self.assertEqual(len(group),2)
                for q in group:
                    self.assertEqual(set(q),{"task","limit"})
                    self.assertEqual(q["limit"],1)
                    self.assertTrue(q["task"])
            with self.assertRaises(ValueError):
                cases.indices(name+"-invalid")


if __name__=="__main__":
    unittest.main()
