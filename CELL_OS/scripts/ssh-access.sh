#!/bin/bash
# Set up or check login in a staged rootfs. Never infer a key from the builder.
set -euo pipefail

key=
if [[ -n ${CELL_SSH_PUBLIC_KEY:-} ]]; then
    [[ $CELL_SSH_PUBLIC_KEY = /* && -f $CELL_SSH_PUBLIC_KEY ]] || {
        echo 'CELL_SSH_PUBLIC_KEY must point to a file inside the builder (absolute path).' >&2
        exit 1
    }
    # Accept one plain OpenSSH public key. Drop the optional user@host comment.
    # ssh-keygen -l alone also accepts private keys and multi-key files.
    if ! key=$(LC_ALL=C awk '
        NR > 1 || $1 !~ /^(ssh-|ecdsa-|sk-)/ || $2 !~ /^[A-Za-z0-9+\/]+=*$/ { exit 1 }
        { print $1, $2 }
    ' "$CELL_SSH_PUBLIC_KEY") || ! ssh-keygen -lf - <<<"$key" >/dev/null 2>&1; then
        echo 'Expected a single OpenSSH public key without options.' >&2
        exit 1
    fi
fi
[[ $1 != validate ]] || exit 0

root=${2:?staged rootfs required}
[[ -d $root/home/cell && ! $root -ef / ]]
ssh_dir=$root/home/cell/.ssh
auth=$ssh_dir/authorized_keys
sudoers=$root/etc/sudoers.d/cell
rule='cell ALL=(ALL:ALL) NOPASSWD: ALL'
read -r uid gid < <(awk -F: '$1=="cell" {print $3, $4}' "$root/etc/passwd")

case $1 in
    configure)
        systemctl --root="$root" disable ssh.socket
        install -d -o "$uid" -g "$gid" -m700 "$ssh_dir"
        install -o "$uid" -g "$gid" -m600 /dev/null "$auth"
        if [[ -n $key ]]; then
            printf '%s\n' "$key" > "$auth"
            install -o 0 -g 0 -m440 /dev/stdin "$sudoers" <<<"$rule"
            SYSTEMCTL_SKIP_SYSV=1 systemctl --root="$root" enable ssh.service
        else
            rm -f "$sudoers"
            SYSTEMCTL_SKIP_SYSV=1 systemctl --root="$root" disable ssh.service
        fi
        ;;
    verify)
        [[ -d $ssh_dir && ! -L $ssh_dir && -f $auth && ! -L $auth ]]
        [[ $(stat -c '%a:%u:%g' "$ssh_dir") = "700:$uid:$gid" ]]
        [[ $(stat -c '%a:%u:%g' "$auth") = "600:$uid:$gid" ]]
        if [[ -n $key ]]; then
            cmp -s - "$auth" <<<"$key"
            [[ -f $sudoers && ! -L $sudoers ]]
            cmp -s - "$sudoers" <<<"$rule"
            [[ $(stat -c '%a:%u:%g' "$sudoers") = 440:0:0 ]]
            [[ $(systemctl --root="$root" is-enabled ssh.service) = enabled ]]
        else
            [[ ! -s $auth && ! -e $sudoers && ! -L $sudoers ]]
            [[ $(systemctl --root="$root" is-enabled ssh.service) = disabled ]]
        fi
        [[ $(systemctl --root="$root" is-enabled ssh.socket) = disabled ]]
        ;;
    *) exit 2 ;;
esac
