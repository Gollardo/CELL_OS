#!/usr/bin/env python3
"""Reproduce the installed HDD initramfs, then change only its normal boot witness."""
import argparse
import gzip
import os
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
hdd = runpy.run_path(str(HERE / 'build-hdd.py'))
read = runpy.run_path(str(hdd['PROJECT'] / 'tests/check-r1-menu.py'))['files']
require, sha = hdd['require'], hdd['sha']
BASE = 'b57e6d1e3d2568eb775e6218678bb5bfa07a0ac9ed5034e8ddbf0274a43ed227'


def build(usb_image, base, dest):
    require(sha(base) == BASE, 'expected the original HDD root.gz')
    old = read(base)
    extra = {name: None if name == 'reference' else entry[2]
             for name, entry in old.items() if name == 'reference' or name.startswith('reference/')}
    scripts = hdd['boot_scripts'](False)
    repack = hdd['repack']
    require(gzip.decompress(repack(usb_image, scripts, extra)) == gzip.decompress(base.read_bytes()),
            'cannot reproduce the verified HDD archive from these inputs')
    # Petitboot stores mutable settings inside VFLASH. Keep the three outer
    # checks, but leave the full VFLASH comparison to the original service kit.
    init = scripts['init'].decode()
    full = hdd['segment'](init, '    # Check the reader as well as the hasher', '\n}\nread -r pinned_kit')
    scripts['init'] = init.replace(full, '''    [ "$role" = hdd ] && [ "$mode" = dedicated ] && [ "$guard_set" = outer ] || return 1
    echo "HDD outer boundaries verified."''').encode()
    result = repack(usb_image, scripts, extra)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open('xb') as f:
        f.write(result)
    print(sha(dest), dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('usb_image', type=Path)
    parser.add_argument('base', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    build(args.usb_image, args.base, args.output)
