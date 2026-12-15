"""Check the real USB launcher against a mock Petitboot. No hardware commands."""
import hashlib
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile

folder = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    script = (folder/'go').read_text()
    hook = root/'mock-hook'
    hook.write_text('#!/bin/sh\necho "hook $*" >> "$CALLS"\n')
    loader = root/'kexec'
    loader.write_text('#!/bin/sh\necho "load $*" >> "$CALLS"\nexit "$CODE"\n')
    hook.chmod(0o755)
    loader.chmod(0o755)
    mounts, loaded, calls = (root/k for k in ('mounts', 'loaded', 'calls'))
    script = script.replace('/etc/init.d/kexec', str(hook)).replace(
        '/sys/kernel/kexec_loaded', str(loaded)).replace('/proc/mounts', str(mounts))
    script = '\n'.join('hook_hash=' + hashlib.sha256(hook.read_bytes()).hexdigest()
                        if line.startswith('hook_hash=') else line for line in script.splitlines())
    for name in ('root.gz', 'zImage'):
        (root/name).write_bytes((folder/name).read_bytes())
    (root/'go').write_text(script+'\n')
    (root/'SHA256SUMS').write_text(''.join(
        f'{hashlib.sha256((root/name).read_bytes()).hexdigest()}  {name}\n'
        for name in ('root.gz', 'zImage', 'go')))
    terminal, console = pty.openpty()

    def run(code=0, ssh=''):
        calls.write_text('')
        env = dict(os.environ, PATH=tmp+os.pathsep+os.environ['PATH'], CALLS=str(calls),
                   SSH_CONNECTION=ssh, CODE=str(code))
        result = subprocess.run(['sh', str(root/'go')], stdin=console, stdout=console,
                                stderr=console, env=env)
        return result.returncode, calls.read_text().splitlines()

    try:
        mounts.write_text('/dev/ps3db /disk ext4 ro 0 0\n')
        loaded.write_text('1\n')
        args = (
            Path(__file__).resolve().parents[1]/'configs/region1-hdd.yaboot.conf').read_text()
        append = args.split('append="')[1].split('"')[0]
        load = f'load -l ./zImage --initrd=./root.gz --append=ro {append}'
        assert run() == (0, [load, 'hook stop'])
        assert run(ssh='remote') == (1, [])
        assert run(code=1) == (1, [load])
        loaded.write_text('0\n')
        assert run() == (1, [load])
        loaded.write_text('1\n')
        mounts.write_text('/dev/ps3db /disk ext4 rw 0 0\n')
        assert run() == (1, [])
        mounts.write_text('')
        (root/'root.gz').write_bytes(b'bad')
        assert run() == (1, [])
    finally:
        os.close(terminal)
        os.close(console)
print('PASS: USB uses only the HDD boot role, bad payload and unsafe handoff refused')
