#!/usr/bin/env python3
"""Build a private, additive HDD installer from the exact boot-tested Dedicated kit."""
import argparse
import gzip
import os
from pathlib import Path
import runpy
import tempfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
kit = runpy.run_path(str(HERE / 'prepare-kit.py'))
require, sha, manifest = (kit[k] for k in ('require', 'sha', 'manifest'))
WITNESSES = ['label.bin', 'before-window.bin', 'after-window.bin', 'before-cache.bin', 'vflash.sha256']


def segment(source, start, end=None):
    """Reuse the hardware-tested gates. Never splice in a different USB revision."""
    require(source.count(start) == 1, 'missing or ambiguous start ' + start)
    tail = source[source.index(start):]
    if end is None:
        return tail
    require(tail.count(end) == 1, 'missing or ambiguous end ' + end)
    return tail[:tail.index(end)]


def boot_scripts(install):
    init = (HERE / 'init').read_text()
    policy = (HERE / 'r1-dedicated').read_text()
    header = segment(init, '#!/bin/busybox sh', '\nmode=\n')
    header = header.replace('on the experimental USB', 'for CELL HDD')
    geometry = segment(init, '[ "$(cat /sys/module/ps3disk/parameters/otheros_rw)', '\nkit=\n')
    checks = segment(init, 'verify_member() {', 'if [ "$mode" = dedicated ]; then\n    dedicated_console')
    helpers = (segment(policy, 'disk=/dev/cellr1', 'read_only_check() {') +
               segment(policy, 'unlock() {', 'grow_root() {'))
    role = 'hdd-install' if install else 'hdd'
    body = header + '\nrole=' + role + '\n' + (HERE / 'hdd-init').read_text() + geometry + '\n'
    body += 'cd /reference\n' + checks.replace('USB VFLASH', 'embedded VFLASH')
    if install:
        body += segment(init, 'kit=\nfor tick', 'cd "$kit/CELLR1"')
        body += (HERE / 'hdd-install').read_text()
    else:
        body += ('verify_expanded\necho "HDD verified. Starting Debian."\n'
                 'unlock\ncd /\n' + segment(init, 'mount -t ext4 -o rw,nodiscard'))
    return {'init': body.encode(), 'bin/r1-dedicated': helpers.replace('USB ', 'embedded ').encode()}


def repack(source, replacements, additions):
    """Preserve existing newc headers including device numbers, ownership and links."""
    data = gzip.decompress(source.read_bytes())
    buf = bytearray()
    seen = set()

    def add(header, name, content):
        key = name.encode() + b'\0'
        buf.extend(header[:54] + b'%08X' % len(content) + header[62:94] +
                   b'%08X' % len(key) + header[102:] + key)
        buf.extend(bytes(-len(buf) % 4))
        buf.extend(content)
        buf.extend(bytes(-len(buf) % 4))

    pos = 0
    while True:
        h = data[pos:pos+110]
        require(len(h) == 110 and h.startswith(b'070701'), 'bad newc')
        end = pos + 110 + int(h[94:102], 16)
        name = data[pos+110:end-1].decode()
        require(name not in seen and int(h[6:14], 16) < 0x10000, 'bad archive entry')
        seen.add(name)
        begin = (end + 3) & ~3
        length = int(h[54:62], 16)
        pos = (begin + length + 3) & ~3
        require(pos <= len(data) and data[end-1] == 0, 'truncated archive')
        if name == 'TRAILER!!!':
            require(not length and not data[pos:].strip(b'\0'), 'unexpected archive tail')
            break
        if name not in {'bin/resize2fs', 'bin/tune2fs'}:
            add(h, name, replacements.get(name, data[begin:begin+length]))
    require(set(replacements) <= seen and not seen.intersection(additions), 'incorrect overlay')
    for inode, (name, value) in enumerate(additions.items(), 0x10000):
        mode = 0o40700 if value is None else 0o100400
        fields = [inode, mode, 0, 0, 2 if value is None else 1, 0, 0, 0, 0, 0, 0, 0, 0]
        add(b'070701' + b''.join(b'%08X' % f for f in fields), name, value or b'')
    add(h, name='TRAILER!!!', content=b'')
    buf.extend(bytes(-len(buf) % 512))
    return gzip.compress(bytes(buf), compresslevel=9, mtime=0)


def sums(paths):
    return ''.join(f'{sha(path)}  {name}\n' for name, path in paths.items()).encode()


def build(usb, digest, dest):
    require(not dest.exists() and not dest.is_symlink(), 'choose a fresh output directory')
    require(sha(usb / 'USB.SHA256') == digest, 'unexpected USB release')
    names = ['boot/' + n for n in ('SHA256SUMS', 'r1-zImage', 'r1-initramfs.gz', 'r1-menu.gz',
                                   'FULL.SHA256', 'r1-full-zImage', 'r1-full.gz')]
    names += ['etc/yaboot.conf', 'r1-boot.sh', 'CELLR1/SHA256SUMS']
    anchors = manifest(usb / 'USB.SHA256', names)
    for name in names:
        require(sha(usb / name) == anchors[name], 'USB release mismatch ' + name)
    root = usb / 'CELLR1'
    source = usb / 'boot/r1-full.gz'
    kernel = usb / 'boot/r1-full-zImage'
    require(sha(usb / 'r1-boot.sh') == sha(HERE / 'r1-boot.sh'), 'unexpected shell handoff')
    old = runpy.run_path(str(PROJECT / 'tests/check-r1-menu.py'))['files'](source)
    for name in ['init', 'bin/r1-dedicated', 'bin/vflash-diagnose']:
        require(old[name][2] == (HERE / Path(name).name).read_bytes(), 'unmatched gate ' + name)
    pin, *groups = old['cell-r1.reference'][2].decode().splitlines()
    vf, *groups2 = old['cell-r1.maint-reference'][2].decode().splitlines()
    require(pin == anchors['CELLR1/SHA256SUMS'] and len(groups) == 256 and groups == groups2,
            'kit identity or VFLASH reference mismatch')
    outer = manifest(root / 'SHA256SUMS', ['metadata.sha256', 'backup.sha256', 'debian.ext4'])
    require(sha(root / 'metadata.sha256') == outer['metadata.sha256'], 'bad metadata manifest')
    metadata = manifest(root / 'metadata.sha256', WITNESSES)
    for name in WITNESSES:
        require(sha(root / name) == metadata[name], 'wrong witness ' + name)
    require(vf == (root / 'vflash.sha256').read_text().strip(), 'wrong VFLASH profile')
    extra = {'reference': None}
    for name in ['SHA256SUMS', 'metadata.sha256', *WITNESSES]:
        extra['reference/' + name] = (root / name).read_bytes()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp) / 'HDD'
        folder.mkdir(mode=0o700)
        conf = (PROJECT / 'configs/region1-hdd.yaboot.conf').read_text()
        expected = (usb / 'etc/yaboot.conf').read_text().replace('cell.r1=dedicated', 'cell.r1=hdd')
        expected = expected.replace('r1-full-zImage', 'cell-hdd/zImage').replace('r1-full.gz', 'cell-hdd/root.gz')
        require(conf == expected and 'label=R1MAINT\n' in conf, 'unapproved boot menu change')
        (folder / 'menu').write_text(conf)
        (folder / 'root.gz').write_bytes(repack(source, boot_scripts(False), extra))
        extra['payload.sha256'] = sums({'zImage': kernel, 'root.gz': folder / 'root.gz', 'menu': folder / 'menu'})
        (folder / 'install.gz').write_bytes(repack(source, boot_scripts(True), extra))
        hook = segment((HERE / 'r1-boot.sh').read_text(), 'hook=/etc/init.d/kexec')
        (folder / 'go').write_text((HERE / 'hdd-go').read_text() + hook)
        entries = {'../boot/r1-full-zImage': kernel}
        entries.update({n: folder / n for n in ['go', 'install.gz', 'root.gz', 'menu']})
        (folder / 'SHA256SUMS').write_bytes(sums(entries))
        folder.rename(dest)
    print('HDD installer ready, manifest SHA-256', sha(dest / 'SHA256SUMS'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('usb', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--usb-sha256', required=True, help='trusted digest of the installed USB.SHA256')
    args = parser.parse_args()
    os.umask(0o077)
    build(args.usb, args.usb_sha256, args.output)
