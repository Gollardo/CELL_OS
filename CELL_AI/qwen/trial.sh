#!/bin/bash
# From the project root. Provide only the basename of a private weight directory.
set -euo pipefail
export LC_ALL=C
umask 077
[[ ${CELL_PS3_HOST:?} =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]
[[ $1 =~ ^\.qwen\.[a-zA-Z0-9]{8}$ && $2 =~ ^[1-5]$ ]]
root=${3:-build/qwen-coder}
kind=${4:-baseline}
case "$kind" in
    baseline) modes=(scalar optimized spu) ;;
    expand) modes=(spu expanded) ;;
    *) exit 2 ;;
esac
script=$(python3 -c 'import shlex; print(shlex.quote(open("qwen/device.sh").read()))')
cd "$root"
shasum -a 256 -c manifest.sha256
n=$(python3 -c 'import json; print(len(json.load(open("reference.json"))["output"]))')
[[ $n =~ ^([1-9]|[12][0-9]|3[0-2])$ ]]
mkdir "round-$2"
COPYFILE_DISABLE=1 tar --format=ustar -cf - "${modes[@]}" input.ids manifest.sha256 |
    ssh -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=12 -o ServerAliveInterval=30 \
        "cell@$CELL_PS3_HOST" "bash -c $script trial $1 $2 $n $kind" |
    tar -xf - -C "round-$2"
