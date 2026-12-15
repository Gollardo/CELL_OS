#!/usr/bin/env python3
"""Read two backup network names locally and send only derived keys over SSH."""
from getpass import getpass, GetPassWarning
import hashlib
from pathlib import Path
import resource
import subprocess
import sys
import warnings


def collect(names):
    if len(names) != 2 or len(set(names)) != 2 or not all(1 <= len(s) <= 32 for s in names):
        raise SystemExit('Нужны два разных имени сети длиной от 1 до 32 байт.')
    keys = []
    previous = None
    for ssid in names:
        print(f'Сеть {ssid.decode("utf-8")!r}')
        if previous is not None:
            print('Если пароль такой же, как у первой запасной сети, нажмите Enter.')
        while True:
            password = getpass('Пароль WPA2 (ввод скрыт): ').encode()
            if not password and previous is not None:
                password = previous
                break
            if not 8 <= len(password) <= 63:
                print('Введите от 8 до 63 байт.')
                continue
            if getpass('Повторите пароль: ').encode() == password:
                break
            print('Ввод не совпал. Повторите.')
        key = hashlib.pbkdf2_hmac('sha1', password, ssid, 4096, 32)
        keys.append(f'{ssid.hex()} {key.hex()}\n'.encode('ascii'))
        previous = password
    return b''.join(keys)


if __name__ == '__main__':
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('Откройте в Терминале Mac.')
    warnings.simplefilter('error', GetPassWarning)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    root = Path(__file__).resolve().parents[2]
    names = (root/'build/stage02/backup-networks').read_bytes().splitlines()
    data = collect(names)
    result = subprocess.run(['bash', str(root/'scripts/wifi/ssh.command'),
                             'ulimit -c 0 && sudo -n /usr/bin/perl CELL_AI/setup/jupiter/add-networks.pl'],
                            input=data)
    if result.returncode:
        raise SystemExit('Профили не подтверждены. Сообщите об ошибке без паролей.')
    print('Обе сети сохранены. Проверка паролей произойдёт при подключении к каждой точке.')
