#!/bin/bash
# Offline test in the Linux builder. All keys and root filesystems are temporary.
set -euo pipefail
script=$(cd "$(dirname "$0")/../scripts" && pwd)/ssh-access.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
unset CELL_SSH_PUBLIC_KEY
root=$tmp/root
auth=$root/home/cell/.ssh/authorized_keys
mkdir -p "$root"/{home/cell,etc/sudoers.d,etc/systemd/system,usr/lib/systemd/system}
echo 'cell:x:1001:1002::/home/cell:/bin/bash' > "$root/etc/passwd"
echo '[Unit]' > "$root/usr/lib/systemd/system/multi-user.target"
for unit in ssh.service ssh.socket; do
    printf '[Install]\nWantedBy=multi-user.target\n' > "$root/usr/lib/systemd/system/$unit"
done
ssh-keygen -q -t ed25519 -N '' -C 'private-comment' -f client

reject() {
    if bash "$script" "$@" >output 2>&1; then
        echo "Unexpected SSH access check success: $1" >&2
        exit 1
    fi
}

# Even if a local public key is present, nothing is authorized implicitly.
bash "$script" validate
bash "$script" configure "$root"
bash "$script" verify "$root"
[[ ! -s $auth && ! -e $root/etc/sudoers.d/cell ]]
cat client.pub > "$auth"
reject verify "$root"

touch empty
echo 'ssh-ed25519 invalid' > malformed
cat client.pub client.pub > multiple
printf 'restrict %s\n' "$(cat client.pub)" > options
for bad in missing client empty malformed multiple options; do
    CELL_SSH_PUBLIC_KEY=$tmp/$bad reject validate
    if grep -qE 'private-comment|SHA256:|PRIVATE KEY' output; then exit 1; fi
done

export CELL_SSH_PUBLIC_KEY=$tmp/client.pub
bash "$script" validate
bash "$script" configure "$root"
bash "$script" verify "$root"
cut -d' ' -f1,2 client.pub | cmp - "$auth"
grep -q 'NOPASSWD: ALL' "$root/etc/sudoers.d/cell"
chmod 644 "$auth"
reject verify "$root"

# Reconfiguring the same tree must clear both login and sudo access.
unset CELL_SSH_PUBLIC_KEY
bash "$script" configure "$root"
bash "$script" verify "$root"
echo 'PASS: keyless and opt-in SSH access, input rejection and stale access removal'
