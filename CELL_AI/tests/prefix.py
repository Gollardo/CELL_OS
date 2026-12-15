"""Check exact token reuse and the order of the paired experiments."""
from contextlib import redirect_stderr
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"qwen/stream"))
import agent
import prefix_cases as cases


class Prefix(unittest.TestCase):
    def test_sizes(self):
        for old in ([],[1],[1,2],list(range(64))):
            for new in ([0],[1],[1,2],[1,3],[1,2,3],list(range(64))):
                expected=max(n for n in range(len(new)) if old[:n]==new[:n])
                self.assertEqual(agent.common_prefix(old,new,False),expected)
                self.assertEqual(agent.common_prefix(old,new,True),0)

    def test_pairs(self):
        tasks=cases.tasks()
        self.assertEqual(len(tasks),8)
        self.assertEqual([t["expected"] for t in tasks],list("AB"*4))
        for name in cases.NAMES[2:]:
            first=cases.plan(name)[:8]
            last=cases.plan(name)[8:]
            self.assertEqual([i for i,_ in first],[i for i,_ in last])
            self.assertEqual(sorted(i for i,_ in last),list(range(8)))
            self.assertTrue(first[0][1] and last[0][1])
            self.assertEqual(sum(r for _,r in first+last),9)
            inputs=cases.requests(name)
            self.assertTrue(all(set(q)=={"task","limit","reset"} and q["limit"]==1 for q in inputs))

    def test_mode(self):
        for extra in ("--batch","--batch-wire","--meter","--warm-probe"):
            with patch.object(agent.subprocess,"Popen") as run, \
                    patch.object(sys,"argv",["test","--prefix",extra]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                agent.main()
            run.assert_not_called()


if __name__=="__main__":
    unittest.main()
