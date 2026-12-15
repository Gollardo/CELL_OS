#!/usr/bin/env python3
"""Check a private menu tree against the known-good shell kit before copying."""
import argparse
import gzip
from pathlib import Path
import runpy

project = Path(__file__).resolve().parents[1]
kit = runpy.run_path(str(project / "scripts/region1/prepare-kit.py"))
require, sha = kit["require"], kit["sha"]


def files(path):
    # Inspect the newc data without unpacking any device nodes.
    data = gzip.decompress(path.read_bytes())
    offset, entries = 0, {}
    while True:
        header = data[offset:offset+110]
        require(len(header) == 110 and header.startswith(b"070701"), "bad newc header")
        length = int(header[54:62], 16)
        name_end = offset + 110 + int(header[94:102], 16)
        name = data[offset+110:name_end-1].decode()
        start = (name_end + 3) & ~3
        offset = (start + length + 3) & ~3
        require(name and name not in entries and offset <= len(data) and data[name_end-1] == 0,
                "duplicate or truncated newc entry")
        if name == "TRAILER!!!":
            require(not length and not data[offset:].strip(b"\0"), "trailing archive")
            return entries
        entries[name] = (header[14:38], header[62:94], data[start:start+length])


def check(old, new, item):
    require(kit["petitboot_item"]("R1MAINT") == item, "unexpected saved menu item")
    conf = (new / "etc/yaboot.conf").read_text()
    stanza = (old / "etc/yaboot.conf").read_text().split("image=")
    original, = [s for s in stanza[1:] if "label=R1MAINT\n" in s]
    wanted = original.replace("r1-initramfs.gz", "r1-menu.gz").replace("cell.r1=maint", "cell.r1=menu")
    require(conf == "default=R1MAINT\ntimeout=50\nimage=" + wanted, "unexpected Petitboot entry")
    for name in ("boot/r1-zImage", "boot/r1-initramfs.gz", "boot/SHA256SUMS", "r1-boot.sh",
                 "CELLR1/SHA256SUMS", "CELLR1/metadata.sha256", "CELLR1/backup.sha256"):
        require(sha(old / name) == sha(new / name), "changed " + name)
    before = files(old / "boot/r1-initramfs.gz")
    after = files(new / "boot/r1-menu.gz")
    init = after.pop("init")
    require(init[:2] == before.pop("init")[:2] and before == after, "changed fallback payload or references")
    require(init[2] == (project / "scripts/region1/init").read_bytes(), "stale menu")
    pin, *groups = after["cell-r1.reference"][2].decode().splitlines()
    vflash, *other = after["cell-r1.maint-reference"][2].decode().splitlines()
    require(len(groups) == 256 and groups == other and pin == sha(old / "CELLR1/SHA256SUMS")
            and vflash == (old / "CELLR1/vflash.sha256").read_text().strip(), "wrong menu binding")
    print("PASS: single saved label, only init changed, fallback, kit pin and VFLASH references preserved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--item", type=lambda value: int(value, 16), required=True)
    args = parser.parse_args()
    check(args.old, args.new, args.item)
