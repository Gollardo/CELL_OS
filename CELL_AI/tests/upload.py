"""Protocol tests without an SSH connection or model weights."""
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"qwen/stream"))
import agent


class Upload(unittest.TestCase):
    def test_denied(self):
        for response in (b"",b"error\n",b"CELL_AI_UPLOAD_READY",b"X"*256+b"\n"):
            proc=SimpleNamespace(stdin=io.BytesIO(),stdout=io.BytesIO(response))
            model=Mock()
            with self.subTest(response=response),self.assertRaises(RuntimeError):
                agent.upload(proc,b"exe",model)
            model.open.assert_not_called()
            self.assertEqual(proc.stdin.getvalue(),b"exe")

    def test_accepted(self):
        proc=SimpleNamespace(stdin=io.BytesIO(),stdout=io.BytesIO(b"CELL_AI_UPLOAD_READY\nnext\n"))
        model=Mock()
        model.open.return_value=io.BytesIO(b"weights")
        agent.upload(proc,b"exe",model)
        self.assertEqual(proc.stdin.getvalue(),b"exeweights")
        self.assertEqual(proc.stdout.readline(),b"next\n")
        model.open.assert_called_once_with("rb")


if __name__=="__main__":
    unittest.main()
