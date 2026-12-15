"""Run the actual publication function on fixtures in a temporary directory."""
import hashlib
from pathlib import Path
import subprocess
import tempfile

source = (Path(__file__).resolve().parents[1]/'scripts/wifi/hdd-kernel.sh').read_text()
functions = source[source.index('check() {'):source.index('preflight() {')]
functions += source[source.index('publish() {'):source.index('case ${1:-}')]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    boot = root/'boot'
    boot.mkdir()
    shell = root/'run'
    config = 'set -euo pipefail\ndir=boot\nsrc=.\nconf=conf\n'
    for name in ('old', 'new', 'ram', 'menu'):
        config += f'{name}={hashlib.sha256(name.encode()).hexdigest()}\n'
    shell.write_text(config + functions + 'publish "$1"\n')

    def test(action, success=True):
        result = subprocess.run(['bash', 'run', action], cwd=root, capture_output=True)
        assert bool(result.returncode) != success, result

    (boot/'zImage').write_text('old')
    (boot/'root.gz').write_text('ram')
    (boot/'menu').write_text('menu')
    (root/'conf').write_text('menu')
    (root/'zImage').write_text('corrupt')
    test('install', False)
    (root/'zImage').write_text('new')
    (root/'conf').write_text('other')
    test('install', False)
    (root/'conf').write_text('menu')
    assert (boot/'zImage').read_text() == 'old'
    test('install')
    assert (boot/'zImage').read_text() == 'new'
    assert (boot/'zImage.stage01').read_text() == 'old'
    test('install', False)
    test('rollback')
    assert (boot/'zImage').read_text() == 'old'
    assert (boot/'root.gz').read_text() == 'ram'
    assert (boot/'menu').read_text() == (root/'conf').read_text() == 'menu'
    (boot/'zImage.stage01').write_text('other')
    test('install', False)
print('PASS: verified atomic kernel switch and rollback, refused bad files')
