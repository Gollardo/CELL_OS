#!/usr/bin/env python3
"""Verify the PS3 acquisition and prepare a private, FAT32-compatible boot/recovery kit on the Mac."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[2]
GIB = 1 << 30
MIB = 1 << 20
SECTOR = 512
START = 524304
IMAGES = {"ps3da-first-512MiB.img": 512 * MIB, "ps3db-first-4GiB.img": 4 * GIB,
          "ps3dc-full.img": 4194296 * SECTOR}
GUARDS = {"after-window.bin": 4096, "before-cache.bin": 4096}
# First line pins the kit. Each remaining line describes 1 MiB and its 16 pieces.
REFERENCE_SIZE = 65 * (1 + 256 * 17)
REFERENCE_TEMPLATE = b"CELL-R1-UNBOUND-REFERENCE\n".ljust(REFERENCE_SIZE, b".")
MAINT_TEMPLATE = b"CELL-R1-UNBOUND-MAINTENANCE\n".ljust(REFERENCE_SIZE, b".")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hash_stream(f, path.stat().st_size)


def hash_stream(f, count, out=None):
    h = hashlib.sha256()
    while count:
        data = f.read(min(MIB, count))
        require(data, "short input")
        if out is not None:
            out.write(data)
        h.update(data)
        count -= len(data)
    return h.hexdigest()


def manifest(path, expected_names):
    records = {}
    for line in path.read_text().splitlines():
        h, name = line.split(maxsplit=1)
        name = name.removeprefix("*").removeprefix("./")
        require(len(h) == 64 and all(c in "0123456789abcdef" for c in h) and
                name not in records, "malformed SHA256SUMS")
        records[name] = h
    require(set(records) == set(expected_names), "unexpected manifest entries")
    return records


def verify_files(directory, names):
    records = manifest(directory / "SHA256SUMS", names)
    for name in names:
        path = directory / name
        require(stat.S_ISREG(path.lstat().st_mode), f"expected regular file {name}")
        require(not isinstance(names, dict) or path.stat().st_size == names[name], f"wrong size of {name}")
        require(sha(path) == records[name], f"SHA-256 mismatch in {name}")
    return records


def group_hashes(data):
    return " ".join(hashlib.sha256(part).hexdigest() for part in
                    [data, *(data[i:i+65536] for i in range(0, len(data), 65536))])


def petitboot_item(label):
    # This PS3's yaboot parser has a null device name. The old PS3 UI
    # hashes the rendered device name followed by the option name.
    h = 0
    for byte in ("(null)" + label).encode("ascii"):
        h = (h << 4) + byte
        h = (h ^ ((h & 0xf0000000) >> 24)) & 0x0fffffff
    return h


def maintenance_group(data, item):
    # The console's OtherOS header is 256 KiB into VFLASH group 231.
    area = 256 * 1024
    require(data[area:area+16] == b"cell_ext_os_area" and
            struct.unpack_from(">3I", data, area+16) == (1, 2, 4), "unexpected OtherOS header")
    db = area + 2 * SECTOR
    require(data[db:db+6] == b"-db-\0\1", "unexpected OtherOS database")
    index, count = struct.unpack_from(">HH", data, db+12)
    require((index, count) == (544, 57), "unexpected OtherOS 32-bit index")
    entries = data[db+index:db+index+count]
    key = bytes([(3 << 3) | 1])  # Petitboot owner 3, default_item key 1
    require(entries.count(key) == 1, "expected exactly one Petitboot default_item")
    values = db + index + ((count + 7) & ~7)
    pos = values + 4 * entries.index(key)
    require(pos + 4 <= db + 1024, "default_item outside database")
    return data[:pos] + item.to_bytes(4, "big") + data[pos+4:]


def verify(backup, snapshot, item=None, observed_vflash=None):
    require((item is None) == (observed_vflash is None), "supply both maintenance profile arguments")
    if item is not None:
        require(0 <= item <= 0xffffffff and len(observed_vflash) == 64 and
                all(c in "0123456789abcdef" for c in observed_vflash), "invalid maintenance profile")
    hashes = verify_files(backup, IMAGES)
    verify_files(backup / "region1-guards", GUARDS)
    observed = json.loads(subprocess.check_output([str(PROJECT / "scripts/cell-storage"), "inspect",
                                                    "--snapshot", str(snapshot)]))
    rows = [(r["index"], r["id"], r["start"], r["count"], r["logical"]) for r in observed["regions"]]
    require(sorted(rows) == [(0, 0, 0, 625142448, 512), (1, 1, START, 620423840, 512),
                             (2, 2, 620948152, 4194296, 512)], "guest region geometry mismatch")
    slots = sorted((s["slot"], s["start"], s["count"]) for s in observed["slots"])
    require(slots == [(0, 8, 524288), (1, START, 620423840), (2, 620948152, 4194296)],
            "physical slot geometry mismatch")
    with (backup / "ps3da-first-512MiB.img").open("rb") as full, (backup / "ps3db-first-4GiB.img").open("rb") as r1:
        label = full.read(4096)
        require(label == (snapshot / "disklabel.bin").read_bytes(), "physical label differs from double-read snapshot")
        digest = hashlib.sha256()
        groups = []
        maint_groups = []
        maint_digest = hashlib.sha256()
        for i in range(256):
            data = full.read(MIB)
            require(len(data) == MIB, "short VFLASH backup")
            digest.update(data)
            groups.append(group_hashes(data))
            if item is not None:
                if i == 231:
                    data = maintenance_group(data, item)
                    maint_groups.append(group_hashes(data))
                else:
                    maint_groups.append(groups[-1])
                maint_digest.update(data)
        vflash = digest.hexdigest()
        if item is not None:
            require(maint_digest.hexdigest() == observed_vflash, "full maintenance VFLASH digest differs from hardware")
        before = full.read(4096)
        require(full.tell() == START * SECTOR, "region 1 start differs from expected end of metadata")
        while data := full.read(MIB):
            require(r1.read(len(data)) == data, "whole disk and region 1 copies disagree")
    return hashes, label, before, vflash, groups, (observed_vflash, maint_groups) if item is not None else None


def write_sums(directory, name, files):
    (directory / name).write_text("".join(f"{sha(directory / f)}  {f}\n" for f in files))


def bind_initramfs(image, kit_hash, groups, vflash, maintenance):
    archive = gzip.decompress(image.read_bytes())
    if maintenance is not None:
        require(archive.count(MAINT_TEMPLATE) == 1, "release does not support a separate maintenance reference")
    if b"/cell-r1.reference" not in archive and REFERENCE_TEMPLATE not in archive:
        # Older verified releases still authenticate the full hash typed at the console.
        return False
    require(archive.count(REFERENCE_TEMPLATE) == 1, "expected one unbound reference in initramfs")
    reference = ("\n".join([kit_hash, *groups]) + "\n").encode("ascii")
    require(len(reference) == len(REFERENCE_TEMPLATE), "invalid reference table")
    # Equal-sized replacement preserves the offsets and headers in the newc archive.
    archive = archive.replace(REFERENCE_TEMPLATE, reference)
    if MAINT_TEMPLATE in archive:
        require(archive.count(MAINT_TEMPLATE) == 1, "multiple maintenance templates")
        expected, rows = maintenance or (vflash, groups)
        reference = ("\n".join([expected, *rows]) + "\n").encode("ascii")
        require(len(reference) == len(MAINT_TEMPLATE), "invalid maintenance table")
        archive = archive.replace(MAINT_TEMPLATE, reference)
    image.write_bytes(gzip.compress(archive, compresslevel=9, mtime=0))
    return True


def prepare(args, hashes, label, before, vflash, groups, maintenance):
    if args.menu_initramfs:
        require(args.root_from_shell and args.maint_default_item == petitboot_item("R1MAINT"),
                "menu needs the measured R1MAINT profile shared with the shell")
        require(args.installed_kit_sha256 is not None, "missing deployed kit digest")
    if args.root_from_shell:
        # Both shell launches preserve the same measured Petitboot default_item.
        require(maintenance is not None, "shell boot requires a verified maintenance profile")
        vflash, groups = maintenance
    out = args.output
    require(not out.exists() and not out.is_symlink(), "destination exists")
    names = {"r1-zImage", "r1-initramfs.gz", "debian-r1.ext4.gz", "yaboot.conf", "r1-boot.sh"}
    verify_files(args.release, names)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        tree = Path(tmp) / "usb"
        kit = tree / "CELLR1"
        kit.mkdir(mode=0o700, parents=True)
        for sub in ("boot", "etc"):
            (tree / sub).mkdir()
        for f in ("r1-zImage", "r1-initramfs.gz"):
            shutil.copyfile(args.release / f, tree / "boot" / f)
        config = (PROJECT / "configs/region1-menu.yaboot.conf" if args.menu_initramfs
                  else args.release / "yaboot.conf")
        shutil.copyfile(config, tree / "etc/yaboot.conf")
        shutil.copyfile(args.release / "r1-boot.sh", tree / "r1-boot.sh")
        parts = [f"original.{i}" for i in range(4)]
        h = hashlib.sha256()
        with (args.backup / "ps3db-first-4GiB.img").open("rb") as src:
            for name in parts:
                with (kit / name).open("xb") as dst:
                    for _ in range(1024):
                        data = src.read(MIB)
                        require(len(data) == MIB, "short source while staging rollback")
                        h.update(data)
                        dst.write(data)
            require(not src.read(1) and h.hexdigest() == hashes["ps3db-first-4GiB.img"], "rollback source changed")
        (kit / "label.bin").write_bytes(label)
        (kit / "before-window.bin").write_bytes(before)
        for name in GUARDS:
            shutil.copyfile(args.backup / "region1-guards" / name, kit / name)
        (kit / "vflash.sha256").write_text(vflash + "\n")
        write_sums(kit, "metadata.sha256", ("label.bin", "before-window.bin", *GUARDS, "vflash.sha256"))
        write_sums(kit, "backup.sha256", parts)
        # Re-read the staged chunk files as one logical image and compare to the Mac acquisition.
        combined = hashlib.sha256()
        for name in parts:
            with (kit / name).open("rb") as src:
                while data := src.read(MIB):
                    combined.update(data)
        require(combined.hexdigest() == hashes["ps3db-first-4GiB.img"], "staged rollback differs from original")
        with gzip.open(args.release / "debian-r1.ext4.gz", "rb") as src, (kit / "debian.ext4").open("xb") as dst:
            hash_stream(src, GIB, dst)
            require(not src.read(1), "unexpected Debian image size")
        write_sums(kit, "SHA256SUMS", ("metadata.sha256", "backup.sha256", "debian.ext4"))
        pin = sha(kit / "SHA256SUMS")
        if args.installed_kit_sha256 is not None:
            require(pin == args.installed_kit_sha256, "kit differs from the one used for HDD installation")
        bound = bind_initramfs(tree / "boot/r1-initramfs.gz", pin, groups, vflash, maintenance)
        menu_files = ()
        if args.menu_initramfs:
            menu_files = ("boot/r1-menu.gz",)
            menu = tree / menu_files[0]
            shutil.copyfile(args.menu_initramfs, menu)
            require((PROJECT / "scripts/region1/init").read_bytes() in gzip.decompress(menu.read_bytes()),
                    "menu initramfs does not contain the current init")
            require(bound and bind_initramfs(menu, pin, groups, vflash, maintenance), "unbound menu or fallback")
        # Keep the shell's independent check usable even if the menu is damaged.
        write_sums(tree / "boot", "SHA256SUMS", ("r1-zImage", "r1-initramfs.gz"))
        write_sums(tree, "USB.SHA256", ("boot/SHA256SUMS", "boot/r1-zImage", "boot/r1-initramfs.gz",
                                        "etc/yaboot.conf", "r1-boot.sh", "CELLR1/SHA256SUMS", *menu_files))
        require(not out.exists(), "destination appeared during staging")
        tree.rename(out)
    print("Private boot tree:", out)
    print("Mac kit SHA-256" + (" (bound in initramfs)" if bound else " (legacy console prompt)"),
          sha(out / "CELLR1/SHA256SUMS"))


def dedicated(args, hashes, label, before, vflash, groups, maintenance):
    """Derive a separate USB tree without changing the existing HDD/USB identity."""
    old, out = args.installed_tree, args.output
    require(maintenance and args.maint_default_item == petitboot_item("R1MAINT"), "wrong saved option")
    require(not out.exists() and not out.is_symlink(), "destination exists")
    boot = ["boot/SHA256SUMS", "boot/r1-zImage", "boot/r1-initramfs.gz", "etc/yaboot.conf",
            "r1-boot.sh", "CELLR1/SHA256SUMS", "boot/r1-menu.gz"]
    old_files = manifest(old / "USB.SHA256", boot)
    pin = args.installed_kit_sha256
    require(old_files["CELLR1/SHA256SUMS"] == pin, "wrong deployed installation")
    expected, rows = maintenance
    release = ("r1-full-zImage", "r1-full.gz")
    verified = verify_files(args.release, release)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        tree = Path(tmp) / "usb"
        kit = tree / "CELLR1"
        for sub in ("boot", "etc", "CELLR1"):
            (tree / sub).mkdir(mode=0o700, parents=True)
        for name, value in old_files.items():
            shutil.copyfile(old / name, tree / name)
            require(sha(tree / name) == value, f"invalid shell kit file {name}")
        old_kit = old / "CELLR1"
        for name in ("debian.ext4", "metadata.sha256", "backup.sha256"):
            shutil.copyfile(old_kit / name, kit / name)
        verify_files(kit, ("debian.ext4", "metadata.sha256", "backup.sha256"))
        parts = [f"original.{i}" for i in range(4)]
        metadata = ["label.bin", "before-window.bin", *GUARDS, "vflash.sha256"]
        for sums, names in (("metadata.sha256", metadata), ("backup.sha256", parts)):
            for name, digest in manifest(kit / sums, names).items():
                shutil.copyfile(old_kit / name, kit / name)
                require(sha(kit / name) == digest, f"bad kit member {name}")
        require((kit / "vflash.sha256").read_text().strip() == expected and
                (kit / "label.bin").read_bytes() == label and (kit / "before-window.bin").read_bytes() == before,
                "dedicated witnesses differ")
        for name in GUARDS:
            require((kit / name).read_bytes() == (args.backup / "region1-guards" / name).read_bytes(), name)
        combined = hashlib.sha256()
        for name in parts:
            require((kit / name).stat().st_size == GIB, name)
            with (kit / name).open("rb") as f:
                while data := f.read(MIB):
                    combined.update(data)
        require(combined.hexdigest() == hashes["ps3db-first-4GiB.img"], "wrong original 4 GiB")
        for name in release:
            shutil.copyfile(args.release / name, tree / "boot" / name)
            require(sha(tree / "boot" / name) == verified[name], "release changed")
        image = tree / "boot/r1-full.gz"
        raw = gzip.decompress(image.read_bytes())
        for name in ("init", "r1-dedicated"):
            require((PROJECT / "scripts/region1" / name).read_bytes() in raw, "stale " + name)
        require(bind_initramfs(image, pin, rows, expected, maintenance), "unbound dedicated archive")
        shutil.copyfile(PROJECT / "configs/region1-dedicated.yaboot.conf", tree / "etc/yaboot.conf")
        shutil.copyfile(PROJECT / "scripts/region1/r1-boot.sh", tree / "r1-boot.sh")
        write_sums(tree / "boot", "FULL.SHA256", release)
        write_sums(tree, "USB.SHA256", [*boot, "boot/FULL.SHA256", *["boot/"+f for f in release]])
        require(not out.exists(), "destination appeared")
        tree.rename(out)
    print("Dedicated tree ready. One existing root, unchanged manifest, verified witnesses.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["verify", "prepare", "dedicated", "reference-template", "maint-template"])
    p.add_argument("--installed-tree", type=Path, help="known-good local usb-menu tree")
    p.add_argument("--maint-default-item", type=lambda s: int(s, 16), help="Petitboot menu identifier (hex)")
    p.add_argument("--maint-vflash-sha256", help="full VFLASH SHA-256 observed twice in maintenance")
    p.add_argument("--root-from-shell", action="store_true",
                   help="pin Debian to the same verified VFLASH as maintenance for both shell launches")
    p.add_argument("--menu-initramfs", type=Path, help="add the single R1MAINT menu, preserving the shell fallback")
    p.add_argument("--installed-kit-sha256", help="require the exact kit digest used during DEPLOY")
    p.add_argument("--backup", default=Path.home() / "CELL-backup", type=Path)
    p.add_argument("--snapshot", type=Path, help="defaults to region1-guards/snapshot under the backup")
    p.add_argument("--release", default=PROJECT / "dist/region1/release", type=Path)
    p.add_argument("--output", default=PROJECT / "dist/region1/usb", type=Path)
    args = p.parse_args()
    if args.action == "dedicated" and (not args.installed_tree or not args.installed_kit_sha256 or
                                       not args.maint_vflash_sha256 or args.maint_default_item is None):
        p.error("dedicated requires the installed kit and both measured profile parameters")
    if args.menu_initramfs and (not args.root_from_shell or not args.installed_kit_sha256):
        p.error("--menu-initramfs requires --root-from-shell and --installed-kit-sha256")
    if args.root_from_shell and (args.action != "prepare" or args.maint_default_item is None
                                 or args.maint_vflash_sha256 is None):
        p.error("--root-from-shell requires prepare and both maintenance profile arguments")
    if args.action in ("reference-template", "maint-template"):
        sys.stdout.buffer.write(REFERENCE_TEMPLATE if args.action == "reference-template" else MAINT_TEMPLATE)
        sys.exit(0)
    try:
        evidence = verify(args.backup, args.snapshot or args.backup / "region1-guards/snapshot",
                          args.maint_default_item, args.maint_vflash_sha256)
        print("Verified: three backup images, HDD label, complete 256 MiB VFLASH extent, overlap and both external guards.")
        if args.action == "prepare":
            prepare(args, *evidence)
        elif args.action == "dedicated":
            dedicated(args, *evidence)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        p.exit(1, f"STOP: {exc}\n")
