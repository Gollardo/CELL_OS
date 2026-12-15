#!/bin/bash
# Run by the owner from a Mac terminal. passwd handles all input on the PS3.
set -euo pipefail
cd "$(dirname "$0")/../.."
[[ -t 0 && -t 1 ]] || exit 1
printf 'PS3 · Локальный пароль cell. Введите новый пароль два раза. Ввод скрыт.\n'
exec bash scripts/wifi/ssh.command 'sudo -n /usr/bin/passwd cell'
