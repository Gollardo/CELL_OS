#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
url=https://raw.githubusercontent.com/olin000/PS3-Debian/10d0976eb4a547b06b5ffeff6d3df67288a66be3/wifi-jupiter/src
mkdir -p build/stage02/upstream
while read -r hash file; do
    dest=build/stage02/upstream/$file
    if [[ ! -f $dest ]]; then
        curl --fail --location --retry 3 --proto '=https' "$url/$file" -o "$dest.part"
        mv "$dest.part" "$dest"
    fi
    echo "$hash  $dest" | shasum -a 256 -c -
done < configs/wifi/upstream.sha256
