import io
import runpy
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

root = Path(__file__).resolve().parents[1]
conv = runpy.run_path(str(root/'scripts/convert.py'))


class Inputs(unittest.TestCase):
    def test_bad_checkpoint(self):
        for head in [bytes(28), struct.pack('<7i', *conv['HEADER']),
                     struct.pack('>7i', *conv['HEADER'])]:
            with self.assertRaises(ValueError):
                conv['convert_model'](io.BytesIO(head), io.BytesIO())

    def test_bad_token(self):
        for n in (-1, 0, 28, 1):
            with self.assertRaises(ValueError):
                conv['convert_tokenizer'](io.BytesIO(struct.pack('<Ifi', 27, 0., n)), io.BytesIO())

    def test_vocab_roundtrip(self):
        src = io.BytesIO((root/'build/llama2.c/tokenizer.bin').read_bytes())
        dst = io.BytesIO((root/'dist/tokenizer.be.bin').read_bytes())
        self.assertEqual(src.read(4)[::-1], dst.read(4))
        for _ in range(32000):
            pair = struct.unpack('<fi', src.read(8))
            self.assertEqual(pair, struct.unpack('>fi', dst.read(8)))
            self.assertEqual(src.read(pair[1]), dst.read(pair[1]))
        self.assertEqual((src.read(), dst.read()), (b'', b''))

    def test_weights_roundtrip(self):
        from array import array
        with (root/'dist/stories15M.be.bin').open('rb') as dst, (root/'build/stories15M.bin').open('rb') as src:
            while data := src.read(65536):
                words = array('I')
                words.frombytes(dst.read(len(data)))
                words.byteswap()
                self.assertEqual(data, words.tobytes())
            self.assertFalse(dst.read())

    @unittest.skipUnless((root/'build/reference').exists(), 'needs Linux x86_64 build')
    def test_runtime_rejects_bad_inputs(self):
        with TemporaryDirectory() as d:
            for model, tok, error in [
                ('dist/stories15M.be.bin', 'build/llama2.c/tokenizer.bin', b'model shape'),
                ('build/stories15M.bin', 'dist/tokenizer.be.bin', b'tokenizer header'),
                ('dist/tokenizer.be.bin', 'dist/tokenizer.be.bin', b'model length')]:
                p = subprocess.run([root/'build/reference', root/model, root/tok, Path(d)/'unused'],
                                   capture_output=True)
                self.assertEqual(p.returncode, 1)
                self.assertIn(error, p.stderr)


if __name__ == '__main__':
    unittest.main()
