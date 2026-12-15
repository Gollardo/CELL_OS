"""Simulate interruptions and commit on a disposable, sparse regular file only."""
from pathlib import Path
import gzip
import hashlib
import shutil
import subprocess
import tempfile
import sys

repo = Path(__file__).resolve().parents[1]
gib = 1 << 30
end = 620423840*512
old = 4*gib-512
pin = 'b'*64
marker = (b'CELL-R1-ROOT/1 '+pin.encode()+b'\n').ljust(512,b'\0')
canary = b'Z'*4096


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def put(pos,data):
    with img.open('r+b') as f:
        f.seek(pos)
        f.write(data)


def get(pos,n):
    with img.open('rb') as f:
        f.seek(pos)
        return f.read(n)


def call(*args,ok=True):
    p = subprocess.run([*emulator,str(exe),*args],cwd=work,capture_output=True)
    assert (p.returncode==0 if ok else p.returncode==1), (args,p.returncode,p.stderr)
    assert get(end,4096)==canary


builder = len(sys.argv)>1 and sys.argv[1]=='--cell'
base = Path('/work/region1/dedicated') if builder else repo/'build/region1/dedicated'
base.mkdir(parents=True,exist_ok=True)
emulator = ['/work/qemu-ppc64-cell','-cpu','970'] if builder else []
with tempfile.TemporaryDirectory(dir=base) as tmp:
    work=Path(tmp)/'CELLR1'
    work.mkdir()
    img=work/'disk'
    snap=Path(tmp)/'R1SAVE.BIN'
    exe=Path(tmp)/'test-full'
    cc=['powerpc64-linux-gnu-gcc','-static','-mcpu=cell','-mno-vsx'] if builder else ['cc']
    subprocess.run([*cc,'-Wall','-Wextra','-Werror','-O2','-DCELL_FULL_FILE_TEST',
                    str(repo/'scripts/region1/r1-full.c'),'-o',str(exe)],check=True)
    source = (gzip.open('/work/region1/files/debian-r1.ext4.gz','rb') if builder else
              (repo/'dist/region1/usb-menu/CELLR1/debian.ext4').open('rb'))
    with source, img.open('xb') as f:
        shutil.copyfileobj(source,f)
        assert f.tell()==gib
        f.truncate(end+4096)
    put(end,canary)
    put(old,marker)
    put(4*gib,b'G'*4096)
    (work/'after-window.bin').write_bytes(b'G'*4096)
    call('small',pin)
    call('small','c'*64,ok=False)
    call('ready',pin,ok=False)
    call('save',pin)
    call('save',pin,ok=False)
    digest=sha(snap)
    call('begin',pin,'short',ok=False)
    call('undo',pin,digest,ok=False)
    first=get(0,4096)
    put(0,b'X')
    call('begin',pin,digest,ok=False)
    assert get(old,512)==marker and get(end-4096,4096)==bytes(4096)
    put(0,first)
    call('begin',pin,digest)
    call('commit',pin,digest,ok=False)
    call('ready',pin,ok=False)
    assert get(old,512)==bytes(512)
    # Loss of power midway through filesystem changes, then a short/corrupt snapshot.
    put(0,b'X'*4096)
    put(4*gib,b'Y'*4096)
    with snap.open('r+b') as f:
        f.write(b'Q'*4096)
    call('undo',pin,sha(snap),ok=False)
    assert get(0,4096)==b'X'*4096
    with snap.open('r+b') as f:
        f.write(first)
    assert sha(snap)==digest
    call('undo','a'*64,digest,ok=False)
    call('undo',pin,digest)
    call('small',pin)
    assert get(old,512)==marker and get(4*gib,4096)==b'G'*4096
    call('begin',pin,digest)
    # Only the transaction test simulates the new superblock. The actual
    # filesystem growth and fsck run separately in check-r1-resize.py.
    put(1028,(end//4096-1).to_bytes(4,'little'))
    call('commit',pin,'d'*64,ok=False)
    call('ready',pin,ok=False)
    call('commit',pin,digest)
    call('ready',pin)
    call('small',pin,ok=False)
    call('begin',pin,digest,ok=False)
    call('undo',pin,digest,ok=False)
    put(end-1,b'X')
    call('ready',pin,ok=False)
    print('PASS: save, comparison, interrupted growth, corrupt snapshot, recovery, commit, bad marker, outer canary')
