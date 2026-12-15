"""Convert the pinned llama2.c legacy FP32 checkpoint for read-only native mmap."""
from array import array
import hashlib
import math
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
HEADER = (288, 768, 6, 6, 6, 32000, 256)


def validate(model):
    header = struct.unpack('<7i', model.read(28))
    if header != HEADER:
        raise ValueError(f'not TinyStories 15M LE: {header}')
    d, h, n, heads, kv, vocab, ctx = header
    weights = (vocab*d + n*(2*d + 2*d*d + 2*d*(d*kv//heads) + 3*d*h)
               + d + ctx*(d//heads))
    if model.seek(0, 2) != 28 + 4*weights:
        raise ValueError('invalid model length')
    model.seek(0)


def convert_model(src, dst):
    validate(src)
    while block := src.read(1024*1024):
        words = array('I')
        if words.itemsize != 4:
            raise RuntimeError('need 32-bit uint')
        words.frombytes(block)
        words.byteswap()
        dst.write(words.tobytes())


def convert_tokenizer(src, dst):
    maximum, = struct.unpack('<I', src.read(4))
    if maximum != 27:
        raise ValueError('wrong tokenizer')
    dst.write(struct.pack('>I', maximum))
    for _ in range(HEADER[5]):
        record = src.read(8)
        score, length = struct.unpack('<fi', record)
        if not math.isfinite(score) or not 1 <= length <= maximum:
            raise ValueError('invalid token')
        token = src.read(length)
        if len(token) != length:
            raise ValueError('truncated token')
        dst.write(record[0:4][::-1] + record[4:8][::-1] + token)
    if src.read(1):
        raise ValueError('unexpected tokenizer suffix')


if __name__ == '__main__':
    out = ROOT/'dist'
    out.mkdir(exist_ok=True)
    for line in (ROOT/'scripts/upstream.sha256').read_text().splitlines():
        expected, name = line.split()
        path = ROOT/'build'/name
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise SystemExit(f'bad sha256: {path}')
    for name, output, convert in [
        ('stories15M.bin', 'stories15M.be.bin', convert_model),
        ('llama2.c/tokenizer.bin', 'tokenizer.be.bin', convert_tokenizer),
    ]:
        dest = out/output
        temp = dest.with_suffix('.part')
        with (ROOT/'build'/name).open('rb') as src, temp.open('wb') as dst:
            convert(src, dst)
        temp.replace(dest)
        print(hashlib.sha256(dest.read_bytes()).hexdigest(), output)
