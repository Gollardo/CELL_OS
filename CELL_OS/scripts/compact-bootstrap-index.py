"""Limit debootstrap's repeated offline dependency walks to its verified .deb set.

The full signed index is kept in /work. Restore it before using apt again.
Every retained stanza is copied verbatim and checked against the cached package.
"""
from pathlib import Path
import hashlib
import os

root = Path("/work/rootfs")
lists = root / "var/lib/apt/lists"
index, = lists.glob("*_binary-ppc64_Packages")
backup = Path("/work") / (index.name + ".full")
if backup.exists():
    raise SystemExit("Full index already saved")
debs = list((root / "var/cache/apt/archives").glob("*.deb"))
expected = {hashlib.sha256(deb.read_bytes()).hexdigest() for deb in debs}
if not expected:
    raise SystemExit("No cached target packages")
found = set()
chunks = []
for record in index.read_bytes().split(b"\n\n"):
    for line in record.splitlines():
        if line.startswith(b"SHA256: "):
            digest = line[8:].decode()
            if digest in expected:
                found.add(digest)
                chunks.append(record)
            break
if found != expected:
    raise SystemExit(f"Package checksums absent from signed index: {expected - found}")
out = index.with_suffix(".cell-tmp")
out.write_bytes(b"\n\n".join(chunks) + b"\n\n")
os.link(index, backup)
os.replace(out, index)
print(f"Verified {len(expected)} cached package hashes. Offline dependency index: {index.stat().st_size} bytes.")
