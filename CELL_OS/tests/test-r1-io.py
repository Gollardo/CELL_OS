#!/usr/bin/env python3
"""Exercise the actual maintenance algorithms on an external regular-file copy."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GIB = 1 << 30
WINDOW = 4 * GIB


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        while data := f.read(4 << 20):
            h.update(data)
    return h.digest()


def run(args):
    with tempfile.TemporaryDirectory(dir=args.work) as tmp:
        tmp = Path(tmp).resolve()
        disk = tmp / "scratch.img"
        exe = tmp / "r1-file-test"
        subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror", "-DCELL_R1_FILE_TEST",
                        str(ROOT / "scripts/region1/r1-io.c"), "-o", str(exe)], check=True)
        fault_exe = tmp / "r1-fault-test"
        subprocess.run(["cc", "-O2", "-Wall", "-Wextra", "-Werror",
                        str(ROOT / "tests/r1-io-fault.c"), "-o", str(fault_exe)], check=True)
        if sys.platform == "darwin":
            subprocess.run(["cp", "-c", str(args.original), str(disk)], check=True)
        else:
            shutil.copyfile(args.original, disk)
        assert disk.stat().st_size == WINDOW and not disk.samefile(args.original)
        canary = bytes(range(256)) * 16
        with disk.open("ab") as f:
            f.write(canary)
        baseline = digest(disk)
        identity = digest(args.kit / "SHA256SUMS").hex()

        def action(op, allowed=True, key=identity):
            result = subprocess.run([exe, op, key, disk], cwd=args.kit, capture_output=True)
            assert result.returncode == (0 if allowed else 1), (op, result.stderr)
            with disk.open("rb") as f:
                f.seek(WINDOW)
                assert f.read() == canary
        def inject(op, fault, expected):
            result = subprocess.run([fault_exe, op, identity, disk], cwd=args.kit, capture_output=True,
                                    env={**os.environ, "CELL_R1_IO_FAULT": fault})
            assert result.returncode == expected, (op, result.stderr)
            with disk.open("rb") as f:
                f.seek(WINDOW)
                assert f.read() == canary

        action("check-root", False)
        action("compare")
        action("test")
        assert digest(disk) == baseline
        inject("test", "sector", 1)
        assert digest(disk) == baseline
        inject("deploy", "interrupt", 47)
        action("check-root", False)
        action("restore")
        assert digest(disk) == baseline
        # A non-original source blocks a probe and installation before any write.
        with disk.open("r+b") as f:
            b = f.read(1)
            f.seek(0)
            f.write(bytes([b[0] ^ 1]))
        altered = digest(disk)
        action("compare", False)
        action("test", False)
        action("deploy", False)
        assert digest(disk) == altered
        action("restore")
        assert digest(disk) == baseline
        action("deploy")
        action("check-root")
        action("check-root", False, "0" * 64)
        action("deploy", False)
        action("test", False)
        with disk.open("rb") as f, (args.kit / "debian.ext4").open("rb") as payload:
            for _ in range(1024):
                assert f.read(1 << 20) == payload.read(1 << 20)
        inject("restore", "interrupt", 47)
        action("check-root", False)
        action("restore")
        action("check-root", False)
        assert digest(disk) == baseline
        print("PASS: probe + full rollback, stale preimage refusal, deployment, boot marker,"
              " Debian image read-back, recovery after interruption, unchanged external canary")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path, required=True)
    p.add_argument("--original", type=Path, required=True)
    p.add_argument("--work", type=Path, required=True)
    run(p.parse_args())
