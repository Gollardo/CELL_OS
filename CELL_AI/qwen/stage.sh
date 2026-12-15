#!/bin/bash
# Upload only data to a new unprivileged PS3 directory, or remove that copy.
set -euo pipefail
[[ ${CELL_PS3_HOST:?} =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]
conn=(ssh -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=12
      -o ServerAliveInterval=20 "cell@$CELL_PS3_HOST")
sha=f9523886352217ded3aeeef552b381af79d568c6d49a4b9e423288cea56b0a44
case "${1:-}" in
    upload)
        cd "${2:-build/qwen-coder}"
        echo "$sha  model.safetensors" | shasum -a 256 -c - >&2
        "${conn[@]}" 'set -eu
            test "$(id -un)" = cell
            test "$(uname -m)" = ppc64
            umask 077
            exec 9<"$HOME/CELL_AI/bin/cell-chat"
            flock -n 9
            cd "$HOME/CELL_AI/benchmarks"
            test "$(df -k --output=avail . | tail -1)" -gt 3000000
            d=$(mktemp -d .qwen.XXXXXXXX)
            echo "$d" >&2
            cd "$d"
            cat > model.safetensors
            echo "'"$sha"'  model.safetensors" | sha256sum --quiet -c -
            chmod 400 model.safetensors
            echo "$d"' < model.safetensors ;;
    cleanup)
        [[ $2 =~ ^\.qwen\.[a-zA-Z0-9]{8}$ ]]
        "${conn[@]}" 'set -eu
            test "$(id -un)" = cell
            exec 9<"$HOME/CELL_AI/bin/cell-chat"
            flock -n 9
            cd "$HOME/CELL_AI/benchmarks"
            d='"$2"'
            test -O "$d" && test -d "$d" && test ! -L "$d" || exit 1
            file=$d/model.safetensors
            test -O "$file" && test -f "$file" && test ! -L "$file" || exit 1
            echo "'"$sha"'  $file" | sha256sum --quiet -c -
            rm -- "$file"
            rmdir -- "$d"' ;;
    *) echo "Use upload [directory] or cleanup .qwen.XXXXXXXX" >&2; exit 2 ;;
esac
