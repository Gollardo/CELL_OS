"""Rehearse the full-size offline migration on a disposable regular file in CELL."""
import ctypes
import fcntl
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import signal
import struct
import subprocess
import tempfile
import time

base = Path('/work/region1')
image = base/'files/debian-r1.ext4.gz'
blocks = 620423840 // 8 - 1
qemu = ['/work/qemu-ppc64-cell', '-cpu', '970', '-L', '/work/rootfs']
libc = ctypes.CDLL(None, use_errno=True)


def sparse(fd):
    # With the writer stopped, turn ONLY all-zero extents of the disposable
    # image into holes. Never use a drive, mount point or caller-provided image.
    start = 1 << 30
    while True:
        buf = bytearray(32 + 56*256)
        struct.pack_into('=QQIIII', buf, 0, start, (1 << 64)-1-start, 1, 0, 256, 0)
        fcntl.ioctl(fd, 0xc020660b, buf)  # FS_IOC_FIEMAP
        count = struct.unpack_from('=I', buf, 20)[0]
        if not count:
            break
        for i in range(count):
            pos, _, length = struct.unpack_from('=QQQ', buf, 32+56*i)
            start = pos+length
            pos = max(pos, 1 << 30)
            while pos < start:
                n = min(1 << 20, start-pos)
                if os.pread(fd, n, pos) == bytes(n):
                    if libc.fallocate(fd, 3, ctypes.c_longlong(pos), ctypes.c_longlong(n)):
                        raise OSError(ctypes.get_errno(), 'hole punch')
                pos += n


def run(cmd, *args):
    print(cmd, *args, flush=True)
    p = subprocess.Popen([*qemu, '/work/rootfs/usr/sbin/'+cmd, *args, str(disk)] if cmd != 'resize2fs'
                         else [*qemu, '/work/rootfs/usr/sbin/resize2fs', '-p', str(disk), str(blocks)])
    peak = 0
    try:
        while p.poll() is None:
            try:
                for line in Path(f'/proc/{p.pid}/status').read_text().splitlines():
                    if line.startswith('VmHWM:'):
                        peak = max(peak, int(line.split()[1]))
            except (FileNotFoundError, ProcessLookupError):
                pass
            if cmd == 'resize2fs' and disk.stat().st_blocks * 512 > 1500 << 20:
                p.send_signal(signal.SIGSTOP)
                _, status = os.waitpid(p.pid, os.WUNTRACED)
                if not os.WIFSTOPPED(status):
                    p.returncode = os.waitstatus_to_exitcode(status)
                    break
                with disk.open('r+b') as f:
                    sparse(f.fileno())
                if disk.stat().st_blocks * 512 > 2000 << 20:
                    raise RuntimeError('sparse file storage limit')
                p.send_signal(signal.SIGCONT)
            if shutil.disk_usage(disk.parent).free < 1300 << 20:
                raise RuntimeError('insufficient workspace')
            time.sleep(.025)
        assert p.wait() == 0, p.returncode
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    print('QEMU peak KiB', peak, flush=True)


def read_init():
    b = subprocess.check_output(['debugfs','-R','cat /usr/lib/systemd/systemd',str(disk)])
    assert b.startswith(b'\x7fELF')
    return hashlib.sha256(b).digest()


with tempfile.TemporaryDirectory(dir=base/'dedicated') as tmp:
    disk = Path(tmp)/'trial.img'
    assert shutil.disk_usage(tmp).free > 2800 << 20
    with gzip.open(image,'rb') as src, disk.open('xb') as f:
        shutil.copyfileobj(src, f)
        assert f.tell() == 1 << 30
        f.truncate(blocks*4096)
    before = read_init()
    run('e2fsck','-fn','-E','nodiscard')
    run('e2fsck','-fp','-E','nodiscard')
    run('resize2fs')
    run('tune2fs','-m','1')
    run('e2fsck','-fn','-E','nodiscard')
    assert read_init() == before
    with disk.open('rb') as f:
        f.seek(1024)
        sb = f.read(1024)
        assert struct.unpack_from('<I',sb,4)[0] == blocks
        assert sb[104:120].hex() == '2a241dd4df424fc79daff0961f422996'
        print('features', struct.unpack_from('<III',sb,92))
    print('PASS: ppc64 ext4 resize to', blocks, 'blocks, systemd unchanged, UUID preserved')
