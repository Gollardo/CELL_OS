#!/usr/bin/env python3
"""Probe CELL over mDNS from macOS without relying on the local DNS cache."""
import os
from pathlib import Path
import socket
import struct
import subprocess
import time


def query(v6):
    family = socket.AF_INET6 if v6 else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        if v6:
            index = socket.if_nametoindex('en0')
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF, index)
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 255)
            dest = ('ff02::fb', 5353, 0, index)
        else:
            local = subprocess.check_output(['/usr/sbin/ipconfig', 'getifaddr', 'en0'], text=True).strip()
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
            dest = ('224.0.0.251', 5353)
        # An ephemeral source port requests a unicast DNS reply, including the ID.
        ident = os.urandom(2)
        question = b'\x07cell-ai\x05local\0' + struct.pack('!HH', 28 if v6 else 1, 1)
        sock.sendto(ident + struct.pack('!HHHHH', 0, 1, 0, 0, 0) + question, dest)
        sock.settimeout(1.3)
        try:
            data, peer = sock.recvfrom(1500)
        except socket.timeout:
            return False
        return (peer[1] == 5353 and len(data) >= 12 and data[:2] == ident
                and data[2] & 128 and data[3] & 15 == 0 and data[6:8] != b'\0\0'
                and question in data and socket.inet_pton(family, peer[0].split('%')[0]) in data)


if __name__ == '__main__':
    for v6 in (False, True):
        hits = 0
        for _ in range(3):
            hits += int(query(v6))
            time.sleep(0.35)
        print(f'mDNS IPv{6 if v6 else 4}: {hits}/3', flush=True)
        if not hits:
            raise SystemExit('No fresh reply from cell-ai.local')
    # DNS service discovery alone cannot verify the server identity.
    launcher = Path(__file__).with_name('ssh.command')
    subprocess.run(['bash', str(launcher), 'test "$(hostname -s)" = cell-ai && uname -r'],
                   env=dict(os.environ, CELL_WIFI_HOST='cell-ai.local'), check=True)
