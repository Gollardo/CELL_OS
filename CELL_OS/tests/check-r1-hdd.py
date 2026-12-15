#!/usr/bin/env python3
"""Check both shipped images. Substitute hardware, never mount or touch a host disk."""
from pathlib import Path
import argparse
import os
import pty
import runpy
import shutil
import subprocess
import tempfile

project = Path(__file__).resolve().parents[1]
read = runpy.run_path(str(project / 'tests/check-r1-menu.py'))['files']
builder = runpy.run_path(str(project / 'scripts/region1/build-hdd.py'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('usb', type=Path)
parser.add_argument('installer', type=Path)
parser.add_argument('--qemu')
parser.add_argument('--autoboot', type=Path, help='additional normal HDD boot image with a mutable Petitboot timer')
args = parser.parse_args()
usb, folder = args.usb.resolve(), args.installer.resolve()
source = read(usb / 'boot/r1-full.gz')
boot = read(folder / 'root.gz')
setup = read(folder / 'install.gz')
kernel = usb / 'boot/r1-full-zImage'
conf = (folder / 'menu').read_text()
assert conf == (project / 'configs/region1-hdd.yaboot.conf').read_text()
assert 'label=R1MAINT' in conf and 'cell.r1=hdd ' in conf and 'region1_full=1' in conf
assert set(boot) == set(setup) - {'payload.sha256'}
assert set(boot) == (set(source) - {'bin/resize2fs', 'bin/tune2fs'} |
                     {'reference', 'reference/SHA256SUMS', 'reference/metadata.sha256'} |
                     {'reference/'+n for n in builder['WITNESSES']})
assert setup['payload.sha256'][2] == builder['sums']({'zImage': kernel, 'root.gz': folder/'root.gz', 'menu': folder/'menu'})
for key, entry in boot.items():
    if key != 'init':
        assert entry == setup[key]
    if key.startswith('reference/'):
        assert entry[2] == (usb/'CELLR1'/Path(key).name).read_bytes()
    if key in source:
        assert entry[:2] == source[key][:2]
        if key not in ('init', 'bin/r1-dedicated'):
            assert entry == source[key]
for t in (boot, setup):
    assert not any(token in t['bin/r1-dedicated'][2] for token in (b'grow_root', b'undo_pending', b'resize2fs'))
    assert t['init'][2].index(b'    lock_region\n') < t['init'][2].index(b'\nverify_expanded\n')
    assert b'region_catalog' in t['init'][2] and b'guard_set=outer' in t['init'][2]
assert not any(token in boot['init'][2] for token in (b'/sys/class/block/sd',b'$kit',b'INSTALL',b'e2fsck',b'GROW'))
assert b'exec switch_root /root /sbin/init' in boot['init'][2]
assert b'switch_root' not in setup['init'][2]
print('PASS: newc, pinned references, unchanged ppc64 tools, separate boot and installer')
if args.autoboot:
    auto = read(args.autoboot)
    assert auto.keys() == boot.keys() and auto['init'][:2] == boot['init'][:2]
    assert all(auto[k] == boot[k] for k in auto if k != 'init')
    first, last = b'    # Check the reader as well as the hasher', b'\n}\nread -r pinned_kit'
    assert auto['init'][2].startswith(boot['init'][2].split(first)[0])
    assert auto['init'][2].endswith(last + boot['init'][2].split(last)[1])
    assert b'/bin/r1-io vflash' not in auto['init'][2]
    assert b'/bin/r1-io vflash' in setup['init'][2]

def launch_test(d):
    # Simulate the serialised kexec handoff with the real USB file layout.
    base = d/'HDD'
    shutil.copytree(folder, base)
    (d/'boot').mkdir()
    (d/'boot/r1-full-zImage').symlink_to(kernel)
    for line in (base/'SHA256SUMS').read_text().splitlines():
        h, name = line.split()
        assert builder['sha'](base/name) == h
    hook = d/'hook'
    hook.write_text('#!/bin/sh\necho "hook $*" >> "$CALLS"\n')
    hook.chmod(0o755)
    kexec = d/'kexec'
    kexec.write_text('#!/bin/sh\necho "$*" >> "$CALLS"\n')
    kexec.chmod(0o755)
    if Path('/usr/bin/mawk').exists():
        (d/'awk').symlink_to('/usr/bin/mawk')
    script = (base/'go').read_text()
    script = script.replace('/etc/init.d/kexec', str(hook)).replace('/proc/mounts', str(d/'mounts'))
    script = script.replace('/sys/kernel/kexec_loaded', str(d/'loaded'))
    digest = next(line.split('=')[1] for line in script.splitlines() if line.startswith('hook_hash='))
    (base/'mock').write_text(script.replace(digest,builder['sha'](hook)))
    calls = d/'calls'
    a,b = pty.openpty()
    try:
        for case in ('ok','writable','not-loaded','damaged'):
            calls.write_text('')
            (d/'mounts').write_text('/dev/ps3db /disk ext4 '+('rw' if case=='writable' else 'ro')+' 0 0\n')
            (d/'loaded').write_text('0' if case=='not-loaded' else '1')
            if case=='damaged':
                (base/'root.gz').write_text('damaged')
            p = subprocess.run(['/bin/sh',str(base/'mock')],stdin=b,stdout=b,stderr=b,
                env={'PATH':str(d)+':/usr/bin:/bin','CALLS':str(calls)},timeout=20)
            trace = calls.read_text()
            assert (p.returncode==0)==(case=='ok'), (case,trace,p.returncode)
            assert ('hook stop' in trace)==(case=='ok')
            assert ('cell.r1=hdd-install' in trace)==(case in ('ok','not-loaded'))
    finally:
        os.close(a)
        os.close(b)
    print('PASS: Petitboot launcher and refused handoffs')

# No privileged operations. Retain the actual verification sequence, SHA checks,
# confirmed publication and post-check logic, with ordinary files in a scratch tree.
mock = r'''
set -eu
fail() { echo "STOP: $*"; exit 1; }
finish() { exit "$status"; }
sync() { :; }
status=1
locked=no
mount() {
    echo "MOUNT $4"
    case "$4" in
      rw,nodiscard) [ "$locked" = no ] || exit 9; [ "$bad" != mount ];;
      ro,noload) [ "$locked" = yes ] || exit 9;;
      *) exit 9;;
    esac
}
umount() { :; }
e2fsck() { [ "$locked" = yes ] && [ "$bad" != fsck ]; }
mock_blockdev() {
    case "$1" in
      --setro) locked=yes;;
      --setrw) echo UNLOCK; [ "$bad" != unlock ] || return 1; locked=no;;
      --getro) if [ "$bad" = lock ]; then echo 0; elif [ "$locked" = yes ]; then echo 1; else echo 0; fi;;
      --flushbufs) echo FLUSH;;
      *) exit 10;;
    esac
}
mock_full() { echo "CHECK $1"; [ "$locked" = yes ] && [ "$1" != "$bad" ]; }
mock_io() {
    case "$1" in
      outer) [ "$bad" != outer ];;
      vflash) touch "$work/read-vflash"; cat vflash.sha256; [ "$bad" != vflash ];;
      *) return 1;;
    esac
}
sha256sum() {
    if [ "$#" = 0 ]; then
        read -r h
        if [ "$bad" = mismatch ]; then echo 'wrong  -'; else echo "$h  -"; fi
    else command sha256sum "$@"; fi
}
mock_blkid() {
    case "$3" in
      TYPE) echo ext4;;
      UUID) if [ "$bad" = uuid ]; then echo wrong; else echo 2a241dd4-df42-4fc7-9daf-f0961f422996; fi;;
      LABEL) if [ "$bad" = label ]; then echo wrong; else echo CELLR1ROOT; fi;;
    esac
}
mock_ln() { [ "$bad" != publish ] && command ln "$@"; }
'''
def script_for(t):
    parts=builder['segment']
    init=t['init'][2].decode()
    text=mock+parts(init,'role=', '[ "$(cat /sys/module/ps3disk/parameters/otheros_rw)')
    text+=t['bin/r1-dedicated'][2].decode()+'\nwhole=test\nguard_set=outer\nlock_region\n'
    text+=parts(init,'cd /reference\nverify_member', 'kit=\n' if t is setup else '\nfor d in proc sys dev;')
    if t is setup:
        text+='kit=$usb\n'+parts(init,'# PID 1 only.')
        text=text.replace('echo "$action verified.', 'status=0\necho "$action verified.')
        text=text.replace("echo 'Cancelled.", "status=0; echo 'Cancelled.")
    else:
        text+='\necho BOOT\n'
    for k,v in [('/bin/r1-blockdev','mock_blockdev'),('/bin/r1-io','mock_io'),('/bin/blkid','mock_blkid'),
                ('/bin/r1-full','mock_full'),('/bin/vflash-diagnose','false'),('ln -T','mock_ln -T'),
                ('/proc/cmdline','$work/cmdline'),('tree=/root','tree=$work/root'),
                (' /root',' $work/root'),('/reference','$work/reference'),
                ('/tmp/cell-hdd','$work/payload'),('/payload.sha256','$work/payload.sha256'),
                ('/cell-r1.reference','$work/cell-r1.reference')]:
        text=text.replace(k,v)
    return text

def run_cases(d):
    shell=['/bin/bash']
    if args.qemu:
        bb=d/'busybox'
        bb.write_bytes(boot['bin/busybox'][2])
        bb.chmod(0o755)
        shell=[args.qemu,'-cpu','970',str(bb),'sh']
    for name,val in [('init',boot['init'][2]), ('installer',setup['init'][2]),('go',(folder/'go').read_bytes())]:
        (d/name).write_bytes(val)
        subprocess.run(shell+['-n',str(d/name)],check=True)
    (d/'reference').mkdir()
    for name,(_,_,content) in setup.items():
        if name.startswith('reference/') or name in ('payload.sha256','cell-r1.reference'):
            (d/name).write_bytes(content)
    disk=d/'root'
    for sub in ('etc','boot','sbin'):
        (disk/sub).mkdir(parents=True,exist_ok=True)
    (disk/'sbin/init').touch(mode=0o755)
    (disk/'boot/vmlinux').write_text('original')
    menu=disk/'etc/yaboot.conf'
    (d/'HDD/root.gz').unlink()
    (d/'HDD/root.gz').symlink_to(folder/'root.gz')
    def simulate(image,answer='',bad='none',success=False,write=False):
        if (d/'payload').exists():
            shutil.rmtree(d/'payload')
        cmd=conf.split('append="')[1].split('"')[0]
        if image is setup:
            cmd=cmd.replace('cell.r1=hdd','cell.r1=hdd-install')
        (d/'cmdline').write_text(cmd+(' cell.r1=hdd' if bad=='double' else '')+'\n')
        (d/'sim').write_text(script_for(image))
        p=subprocess.run(shell+['sim'],cwd=d,input=answer+'\n',text=True,stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,env=dict(os.environ,bad=bad,work=str(d),usb=str(d)),timeout=30)
        assert (p.returncode==0)==success, (answer,bad,p.returncode,p.stdout[-650:])
        assert ('UNLOCK' in p.stdout)==write, (bad,p.stdout[-650:])
        if success and write:
            assert (answer+' verified.' if image is setup else 'BOOT') in p.stdout, p.stdout
        return p.stdout
    shared = ['lock','label','uuid','outer','samples','ready','double']
    for bad in shared + ['vflash','mismatch']:
        simulate(boot,bad=bad)
    simulate(boot,success=True,write=True)
    if args.autoboot:
        (d/'read-vflash').unlink()
        (d/'auto-init').write_bytes(auto['init'][2])
        subprocess.run(shell+['-n',str(d/'auto-init')],check=True)
        for bad in shared:
            simulate(auto,bad=bad)
        for bad in ['none','vflash','mismatch']:
            simulate(auto,bad=bad,success=True,write=True)
        assert not (d/'read-vflash').exists()
        simulate(setup,'INSTALL',bad='mismatch')
        assert (d/'read-vflash').exists()
        print('PASS: HDD boot ignores mutable Petitboot settings, keeps all other gates, installer refuses mismatch')
    simulate(setup,'INSTALL',bad='fsck')
    simulate(setup,'0',success=True)
    simulate(setup,'INSTALL',bad='ready')
    (d/'HDD/menu').write_text('untrusted')
    simulate(setup,'INSTALL')
    shutil.copyfile(folder/'menu', d/'HDD/menu')
    menu.symlink_to('absent')
    simulate(setup,'INSTALL')
    assert menu.is_symlink()
    menu.unlink()
    menu.write_text('other')
    simulate(setup,'INSTALL')
    assert menu.read_text()=='other'
    menu.unlink()
    simulate(setup,'INSTALL',bad='mount',write=True)
    simulate(setup,'INSTALL',bad='publish',write=True)
    assert not menu.exists()
    simulate(setup,'INSTALL',success=True,write=True)
    assert menu.read_text()==conf and (disk/'boot/vmlinux').read_text()=='original'
    simulate(setup,'INSTALL',success=True)
    simulate(setup,'DISABLE',success=True,write=True)
    assert not menu.exists()
    (disk/'boot/cell-hdd/menu').write_text('other')
    simulate(setup,'INSTALL')
    assert not menu.exists()
    shutil.copyfile(folder/'menu',disk/'boot/cell-hdd/menu')
    simulate(setup,'INSTALL',success=True,write=True)
    (d/'reference/label.bin').write_bytes(b'changed')
    simulate(boot)
    if args.autoboot:
        simulate(auto)
    print('PASS: fail-closed boot, install, cancellation, publication fault, retry and disable on disposable files')
with tempfile.TemporaryDirectory() as tmp:
    launch_test(Path(tmp))
    run_cases(Path(tmp))
