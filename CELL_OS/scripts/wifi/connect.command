#!/usr/bin/env python3
"""Run interactively on the owner's Mac. No password is passed in argv or saved."""
from getpass import getpass
import codecs
import hashlib
from pathlib import Path
import subprocess
import sys

if not sys.stdin.isatty():
    raise SystemExit('Откройте в Терминале Mac.')
root = Path(__file__).resolve().parents[2]
known = root/'build/region1/hdd-known-hosts'
ssh = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
       '-o', 'UpdateHostKeys=no', '-o', f'UserKnownHostsFile={known}', 'cell@192.0.2.5']
scan = """set -eu
test "$(uname -r)" = 6.18.67-cell-ai-wifi
test -f CELL_AI/setup/jupiter/connect.sh
for dev in /sys/class/net/*; do
    case "$(readlink -f "$dev/device/driver")" in
      */ps3_jupiter_sta)
        if sudo -n test -S "/run/wpa_supplicant/${dev##*/}"; then
            sudo -n wpa_cli -i "${dev##*/}" scan_results | cut -f4-
        fi
        exit 0;;
    esac
done
exit 1"""
result = subprocess.run(ssh + [scan], stdout=subprocess.PIPE, check=True)
choices = []
for line in result.stdout.splitlines():
    flags, _, name = line.partition(b'\t')
    if not name or b'WPA2-PSK' not in flags:
        continue
    name = codecs.escape_decode(name)[0]
    if name not in choices and 1 <= len(name) <= 32:
        choices.append(name)
        print(f'{len(choices)}. {name.decode("utf-8", "replace")!r}')
if choices:
    print('0. Скрытая сеть или ручной ввод')
    answer = input('Номер вашей сети 2,4 ГГц: ')
    if not answer.isdecimal() or int(answer) > len(choices):
        raise SystemExit('Неверный номер сети.')
    choice = int(answer)
else:
    choice = 0
ssid = choices[choice-1] if choice else getpass('Имя сети 2,4 ГГц (скрытый ввод): ').encode()
pwd = getpass('Пароль WPA2 (скрытый ввод): ').encode()
if not 1 <= len(ssid) <= 32 or not 8 <= len(pwd) <= 63:
    raise SystemExit('Ожидается имя сети 1–32 байта и пароль 8–63 байта.')
psk = hashlib.pbkdf2_hmac('sha1', pwd, ssid, 4096, 32)
del pwd
subprocess.run(ssh + ['sudo -n bash CELL_AI/setup/jupiter/connect.sh'],
               input=(ssid.hex()+'\n'+psk.hex()+'\n').encode(), check=True)
