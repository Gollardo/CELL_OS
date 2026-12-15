"""Assemble a private, boot-only directory for the owner's Petitboot shell."""
from hashlib import sha256
from pathlib import Path
import sys

project = Path(__file__).resolve().parents[2]
src = project/'dist/stage02/release'
dest = Path(sys.argv[1])
initrd = project/'dist/region1/hdd/HDD/root.gz'
ram = initrd.read_bytes()
kernel = (src/'zImage').read_bytes()
manifest = {name: digest for digest, name in
            (line.split() for line in (src/'WIFI.SHA256').read_text().splitlines())}
if (sha256(ram).hexdigest() != 'b57e6d1e3d2568eb775e6218678bb5bfa07a0ac9ed5034e8ddbf0274a43ed227'
        or sha256(ram).hexdigest() != manifest['initramfs.gz']
        or sha256(kernel).hexdigest() != manifest['zImage']
        or (src/'kernel.release').read_text().strip() != '6.18.67-cell-ai-wifi'):
    raise SystemExit('unexpected boot payload')
boot = (project/'scripts/region1/r1-boot.sh').read_text()
if boot.count('hook=/etc/init.d/kexec') != 1:
    raise SystemExit('unrecognized Petitboot hook')
go = '''#!/bin/sh
# Local, one-time USB launch from Petitboot. No menu or bootloader changes.
set -eu
[ -t 0 ] && [ -t 1 ] && [ -z "${SSH_CONNECTION:-}" ] || exit 1
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS || exit 1
kernel=zImage
ramdisk=root.gz
mode=hdd
window=0
full=' ps3disk.region1_full=1'
''' + boot[boot.index('hook=/etc/init.d/kexec'):]
if 'hdd-install' in go or 'kexec -l' not in go or 'otheros_rw=0' not in go:
    raise SystemExit('unexpected role')
dest.mkdir(mode=0o700, parents=True, exist_ok=False)
files = {'zImage': kernel, 'root.gz': ram, 'go': go.encode()}
for name, data in files.items():
    (dest/name).write_bytes(data)
(dest/'SHA256SUMS').write_text(''.join(f'{sha256(data).hexdigest()}  {name}\n'
                                       for name, data in files.items()))
