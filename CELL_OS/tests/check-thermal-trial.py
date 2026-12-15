"""Simulate the Petitboot tty, mount checks and trial gates. No hardware needed."""
import hashlib
import os
from pathlib import Path
import pty
import subprocess
import tempfile

repo = Path(__file__).resolve().parents[1]
src = repo / 'scripts/thermal'
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    boot = root/'boot'
    hdd = boot/'cell-hdd'
    hdd.mkdir(parents=True)
    (root/'etc').mkdir()
    calls = root/'calls'
    mounts = root/'mounts'
    loaded = root/'loaded'
    hook = root/'hook'
    loader = root/'kexec'
    loader.write_text('#!/bin/sh\necho "load $*" >>"$CALLS"\nexit "$LOAD"\n')
    hook.write_text('#!/bin/sh\necho "hook $*" >>"$CALLS"\n')
    hook.chmod(0o755)
    loader.chmod(0o755)
    text = (src/'hdd-trial.sh').read_text()
    assert text.count('kexec -l ') == 1 and 'kexec -e' not in text
    assert 'ps3_sys_manager.temperature=' not in text
    assert 'poweroff' not in text and 'reboot' not in text
    text = text.replace('/etc/init.d/kexec', str(hook)).replace('/proc/mounts', str(mounts))
    text = text.replace('/sys/kernel/kexec_loaded', str(loaded)).replace('/run/systemd/system', str(root/'absent'))
    text = text.replace('cccb525f10c81c9096038fac5c9435121bafa8e909d3c4a112bbf78f955b29bc',
                        hashlib.sha256(hook.read_bytes()).hexdigest())
    for name in ['zImage.thermal', 'zImage', 'zImage.before-thermal', 'root.gz', '../../etc/yaboot.conf']:
        p = hdd/name
        p.write_text(name.split('.before-')[0])
        line, = [l for l in text.splitlines() if l.strip().startswith('verify ') and l.endswith(' '+name)]
        text = text.replace(line.split()[1], hashlib.sha256(p.read_bytes()).hexdigest())
    trial = boot/'therm'
    trial.write_text(text)
    def check(load=0, ssh=''):
        calls.write_text('')
        env = dict(os.environ, PATH=tmp+os.pathsep+os.environ['PATH'], LOAD=str(load),
                   SSH_CONNECTION=ssh, CALLS=str(calls))
        master,slave = pty.openpty()
        try:
            rc = subprocess.run(['sh', str(trial)], env=env, stdin=slave, stdout=slave, stderr=slave,
                            timeout=5).returncode
            return rc, calls.read_text().splitlines()
        finally:
            os.close(slave)
            os.close(master)
    valid=f'/dev/ps3db {root} ext4 ro,relatime 0 0\n'
    mounts.write_text(valid)
    loaded.write_text('1\n')
    rc, lines = check()
    assert rc==0 and len(lines)==2 and lines[1]=='hook stop'
    assert lines[0].startswith('load -l ./zImage.thermal --initrd=./root.gz --append=ro ')
    args = (repo/'configs/region1-hdd.yaboot.conf').read_text().split('append="')[1].split('"')[0]
    assert lines[0].endswith(args+' cell.thermal=trial')
    assert check(ssh='remote')==(1,[])
    for m in ['',valid.replace(' ro,',' rw,'),valid.replace('ps3db','sda1'),
              valid+'/dev/ps3dc /x vfat rw 0 0\n']:
        mounts.write_text(m)
        assert check()==(1,[])
    mounts.write_text(valid)
    assert check(load=1)==(1,lines[:1])
    loaded.write_text('0\n')
    assert check()==(1,lines[:1])
    loaded.write_text('1\n')
    for f in [hdd/'zImage',hdd/'zImage.thermal',hdd/'root.gz',root/'etc/yaboot.conf',hook]:
        data=f.read_bytes()
        f.write_bytes(b'changed')
        assert check()==(1,[])
        f.write_bytes(data)
    trial=boot/'prev'
    trial.write_text(text)
    (hdd/'zImage').unlink()
    assert check()==(0,[f'load -l ./zImage.before-thermal --initrd=./root.gz --append=ro {args}', 'hook stop'])
    assert check(ssh='remote')==(1,[])
    (hdd/'zImage.before-thermal').write_text('bad')
    assert check()==(1,[])
    # Test the explicit opt-in, a full read, manual off and a missing second sensor.
    sysdir=root/'sys'
    sensor=sysdir/'class/hwmon/hwmon3'
    sensor.mkdir(parents=True)
    gate=sysdir/'module/ps3_sys_manager/parameters/temperature'
    gate.parent.mkdir(parents=True)
    gate.write_text('N')
    for f, val in [('name','ps3sm'),('temp1_label','CELL'),('temp2_label','RSX'),
                   ('temp1_input','63285'),('temp2_input','59500')]:
        (sensor/f).write_text(val+'\n')
    stub=(src/'cell-temps').read_text()
    stub=stub.replace('$EUID','0').replace('$(uname -r)','6.18.67-cell-ai-wifi').replace('$(uname -m)','ppc64')
    stub=stub.replace('/sys/',str(sysdir)+'/').replace('/proc/cmdline',str(root/'cmdline'))
    stub=stub.replace('$(findmnt -no SOURCE /)','/dev/cellr1')
    stub=stub.replace('$(zcat /proc/config.gz | sha256sum | cut -d\' \' -f1)', '$(cat config)')
    (root/'config').write_text('bad')
    def run(*args):
        return subprocess.run(['bash','-c',stub,'cell-temps',*args],cwd=root,capture_output=True,text=True)
    (root/'cmdline').write_text('cell.r1=hdd\n')
    assert run().returncode and gate.read_text().strip()=='N'
    (root/'config').write_text('e04aeda0ee9260c0d0e72d4e5cd8245139cefd16ec94f4439cf2080d043a6e01')
    assert run().returncode==0 and gate.read_text().strip()=='Y'
    assert run('off').returncode==0 and gate.read_text().strip()=='N'
    (root/'cmdline').write_text('cell.r1=usb\n')
    assert run().returncode and gate.read_text().strip()=='N'
    (root/'cmdline').write_text('cell.r1=hdd cell.thermal=trial\n')
    result=run()
    assert result.returncode==0 and 'CELL  63.285 C' in result.stdout and 'RSX  59.500 C' in result.stdout
    assert gate.read_text().strip()=='Y'
    assert run('off').returncode==0 and gate.read_text().strip()=='N'
    (sensor/'temp2_input').unlink()
    assert run().returncode and gate.read_text().strip()=='N'
print("PASS: cold-boot launcher, read-only gates, no SSH launch, checksums, sensor opt-in and failure")
