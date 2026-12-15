"""Compare complete text, generated IDs and all 32000 first-step logits."""
from pathlib import Path
import json
import math
import struct
import sys


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def compare(reference, target):
    def read(prefix, suffix):
        return Path(str(prefix)+suffix).read_bytes()
    ref, got = [json.loads(read(p, '.json')) for p in (reference, target)]
    for key in ('prompt', 'seed', 'temperature', 'prompt_tokens', 'generated', 'ids'):
        require(got[key] == ref[key], 'mismatch '+key)
    require(got['nonfinite'] == 0 and len(got['ids']) == got['generated'] == 64, 'incomplete')
    require(read(reference, '.txt') == read(target, '.txt'), 'different text')
    a = struct.unpack('<32000f', read(reference, '.logits'))
    b = struct.unpack('>32000f', read(target, '.logits'))
    require(all(math.isfinite(x) for x in (*a, *b)), 'non-finite')
    delta = max(abs(x-y) for x, y in zip(a, b))
    require(delta <= 1e-4, f'max abs logit error {delta}')
    require(got['ids'][0] == b.index(max(b)), 'argmax differs')
    print(f'{target}: 64 IDs, text OK, 32000 logits max abs error {delta:g}')


if __name__ == '__main__':
    if len(sys.argv) < 3:
        raise SystemExit('compare.py REFERENCE_PREFIX TARGET_PREFIX [...]')
    for candidate in sys.argv[2:]:
        compare(sys.argv[1], candidate)
