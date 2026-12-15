"""Recheck the archived Q07-17 runs locally. No SSH or external model needed."""
import copy
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import rank_audit as ra


class Report(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=ra.audit.read(ra.ARCHIVE/"Q07-17/summary.json")

    def test_summary(self):
        actual=ra.analyze(self.data)
        self.assertEqual(self.data["summary"],actual)
        runs=actual["runs"]
        self.assertEqual([sum(r[k] for r in runs.values()) for k in ("answers","scores","hidden")],
                         [83,608,78])
        self.assertEqual([runs[n]["correct"] for n in ra.cases.fills.MODES],[9,11])

    def test_damage(self):
        def event(d,name):
            return d["runs"][name]["events"][3]
        for damage in (lambda d:event(d,"pilot")["score_bits"].__setitem__(0,0),
                       lambda d:event(d,"operator")["candidate_ids"].reverse(),
                       lambda d:d["runs"]["name"]["hidden"].reverse(),
                       lambda d:d["plan"]["single1"][0][0]["labels"].reverse(),
                       lambda d:event(d,"single1").update(rsx_hits=-1),
                       lambda d:event(d,"single0").update(seconds=0),
                       lambda d:event(d,"plain").update(ids=[]),
                       lambda d:d["runs"]["plain"]["replies"][0]["answers"][0].update(text="X"),
                       lambda d:d["runs"]["plain"]["events"][-1].update(status=1)):
            data=copy.deepcopy(self.data)
            damage(data)
            with self.assertRaises(ValueError):
                ra.analyze(data)


if __name__=="__main__":
    unittest.main()
