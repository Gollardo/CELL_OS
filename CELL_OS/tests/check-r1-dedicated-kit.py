#!/usr/bin/env python3
"""Verify the actual final USB tree against the installed kit and tested release."""
import argparse
import gzip
from pathlib import Path
import runpy
import struct

project = Path(__file__).resolve().parents[1]
menu = runpy.run_path(str(project / 'tests/check-r1-menu.py'))
files, kit = menu['files'], menu['kit']
require, sha, manifest = kit['require'], kit['sha'], kit['manifest']


def wrapper(image, dedicated):
    b = image.read_bytes()
    require(b[:6] == b'\x7fELF\x01\x02' and b[18:20] == b'\0\x14', 'bad PS3 bootwrapper')
    offset, = struct.unpack_from('>I', b, 32)
    size, count, string_table = struct.unpack_from('>HHH', b, 46)
    strings, = struct.unpack_from('>I', b, offset + string_table*size + 16)
    sections = {}
    for i in range(count):
        index, kind, _, _, start, length = struct.unpack_from('>6I', b, offset+i*size)
        if kind == 1:
            name = b[strings+index:b.index(b'\0', strings+index)]
            require(start+length <= len(b) and name not in sections, 'invalid boot section')
            sections[name] = b[start:start+length]
    kernel = sections[b'.kernel:vmlinux.bin']
    require(not any(sections[b'__builtin_cmdline']), 'unexpected built-in boot flags')
    require((b'ps3disk.region1_full\0' in kernel) == dedicated and
            b'ps3disk.region1_window\0' in kernel and b'ps3disk.otheros_rw\0' in kernel,
            'wrong kernel options in actual boot payload')
    start = kernel.index(b'IKCFG_ST\x1f\x8b') + 8
    config = gzip.decompress(kernel[start:kernel.index(b'IKCFG_ED', start)])
    for feature in ('PPC64', 'CPU_BIG_ENDIAN', 'PS3_DISK', 'PPC_4K_PAGES', 'EXT4_FS', 'VFAT_FS', 'BLK_DEV_INITRD'):
        require(('CONFIG_'+feature+'=y').encode() in config.splitlines(), 'missing ' + feature)
    return config, sections[b'.kernel:dtb']


def check(old, new, release):
    protected = ['boot/SHA256SUMS', 'boot/r1-zImage', 'boot/r1-initramfs.gz',
                 'boot/r1-menu.gz', 'CELLR1/SHA256SUMS']
    original = [*protected, 'etc/yaboot.conf', 'r1-boot.sh']
    boot = ['r1-full-zImage', 'r1-full.gz']
    fresh = [*original, 'boot/FULL.SHA256', *['boot/'+name for name in boot]]
    previous = manifest(old / 'USB.SHA256', original)
    current = manifest(new / 'USB.SHA256', fresh)
    for name in protected:
        require(previous[name] == current[name] == sha(old / name), 'changed ' + name)
    for name, digest in current.items():
        require(sha(new / name) == digest, 'broken ' + name)
    release_hashes = kit['verify_files'](release, boot)
    for name, digest in manifest(new / 'boot/FULL.SHA256', boot).items():
        require(current['boot/'+name] == digest, 'inconsistent launchers')
    require(current['boot/r1-full-zImage'] == release_hashes[boot[0]] and
            current['boot/r1-full-zImage'] != previous['boot/r1-zImage'], 'unexpected kernel')
    require(wrapper(new / 'boot/r1-full-zImage', True) == wrapper(old / 'boot/r1-zImage', False),
            'kernel configuration or target device tree changed')
    for conf, src in [('etc/yaboot.conf', 'configs/region1-dedicated.yaboot.conf'),
                      ('r1-boot.sh', 'scripts/region1/r1-boot.sh')]:
        require(sha(new / conf) == sha(project / src), 'stale ' + conf)
    lines = [line.strip() for line in (new / 'etc/yaboot.conf').read_text().splitlines() if line.strip()]
    require(lines == ['default=R1MAINT', 'timeout=50', 'image=/boot/r1-full-zImage',
                      'label=R1MAINT', 'initrd=/boot/r1-full.gz', 'read-only',
                      'append="cell.r1=dedicated ps3disk.otheros_rw=0 ps3disk.region1_window=0 '
                      'ps3disk.region1_full=1 video=ps3fb:mode:1669"'], 'wrong boot policy')
    previous_init = files(old / 'boot/r1-menu.gz')
    bound = files(new / 'boot/r1-full.gz')
    raw = files(release / 'r1-full.gz')
    for name, placeholder in [('cell-r1.reference', 'REFERENCE_TEMPLATE'),
                              ('cell-r1.maint-reference', 'MAINT_TEMPLATE')]:
        require(raw[name][2] == kit[placeholder] and raw[name][:2] == bound[name][:2] and
                bound[name][2] == previous_init[name][2], 'wrong binding ' + name)
        raw[name] = bound[name]
    require(raw == bound, 'other changes after binding')
    pin, *groups = bound['cell-r1.reference'][2].decode().splitlines()
    vflash, *other = bound['cell-r1.maint-reference'][2].decode().splitlines()
    require(pin == previous['CELLR1/SHA256SUMS'] and len(groups) == 256 and groups == other and
            vflash == (new / 'CELLR1/vflash.sha256').read_text().strip(), 'incorrect VFLASH profile')
    for path in ('init', 'bin/r1-dedicated', 'bin/vflash-diagnose'):
        require(bound[path][2] == (project / 'scripts/region1' / Path(path).name).read_bytes(),
                'unexpected ' + path)
    for path in ['bin/'+n for n in ('busybox', 'blkid', 'r1-io', 'r1-full', 'r1-blockdev',
                                    'e2fsck', 'resize2fs', 'tune2fs')] + ['lib64/ld64.so.1']:
        mode, _, elf = bound[path]
        require(int(mode[:8], 16) & 0o111 and elf[:6] == b'\x7fELF\x02\x02' and
                elf[18:20] == b'\x00\x15', 'expected executable ppc64 BE ' + path)
    require(int(bound['init'][0][:8], 16) & 0o111 and 'dev/console' in bound, 'console not bootable')
    blockdev = bound['bin/r1-blockdev'][2]
    require(b'util-linux' in blockdev and b'BLKROGET' in blockdev and b'BLKROSET' in blockdev and
            b'BLKFLSBUF' in blockdev and blockdev != bound['bin/busybox'][2], 'wrong blockdev')
    init, policy = bound['init'][2], bound['bin/r1-dedicated'][2]
    require(init.index(b'. /bin/r1-dedicated') < init.index(b'\n    lock_region\n') <
            init.index(b'\nkit=') < init.index(b'\n    dedicated_console\n'), 'late read-only lock')
    for option in (b'--setro', b'--getro', b'--setrw', b'--flushbufs'):
        require(b'/bin/r1-blockdev '+option in policy, 'missing util-linux operation')
    require(b'blockdev --' not in (init+policy).replace(b'/bin/r1-blockdev', b''),
            'BusyBox blockdev in lock path')
    private = new / 'CELLR1'
    kit['verify_files'](private, ['metadata.sha256', 'backup.sha256', 'debian.ext4'])
    for name, names in [('backup.sha256', [f'original.{i}' for i in range(4)]),
                        ('metadata.sha256', ['label.bin', 'before-window.bin', *kit['GUARDS'], 'vflash.sha256'])]:
        for member, digest in manifest(private / name, names).items():
            require(sha(private / member) == digest, 'invalid kit member ' + member)
    print('PASS: dedicated kernel, single R1MAINT, saved references, PowerPC executables, original kit and payloads')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ('old', 'new', 'release'):
        parser.add_argument(path, type=Path)
    args = parser.parse_args()
    check(args.old, args.new, args.release)
