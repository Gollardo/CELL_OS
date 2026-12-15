#!/bin/bash
# Mac launcher. Pin the verified HDD host key even after a DHCP address change.
set -euo pipefail
cd "$(dirname "$0")/../.."
host=${CELL_WIFI_HOST:-cell-ai.local}
if [[ $host != cell-ai.local ]]; then
    [[ $host =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ && $host != 192.0.2.5 ]] || exit 1
fi
opts=(-o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=yes
      -o UserKnownHostsFile=build/region1/hdd-known-hosts -o HostKeyAlias=192.0.2.5
      -o UpdateHostKeys=no -o ClearAllForwardings=yes)
if [[ -t 0 && -t 1 ]]; then opts+=(-t); fi
exec ssh "${opts[@]}" "cell@$host" "$@"
