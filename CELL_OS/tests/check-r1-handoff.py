#!/usr/bin/env python3
"""Exercise the local launcher with fake kexec and init services; never boot a kernel."""
import hashlib
import os
from pathlib import Path
import pty
import subprocess
import tempfile


project = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    boot = root / "boot"
    boot.mkdir()
    sums = []
    for name in ("r1-zImage", "r1-initramfs.gz"):
        data = name.encode()
        (boot / name).write_bytes(data)
        sums.append(f"{hashlib.sha256(data).hexdigest()}  {name}\n")
    (boot / "SHA256SUMS").write_text("".join(sums))

    calls = root / "calls"
    loader = root / "kexec"
    loader.write_text('#!/bin/sh\necho "load $*" >> "$CALLS"\nexit "$LOAD_STATUS"\n')
    loader.chmod(0o755)
    hook = root / "stop-hook"
    hook.write_text('#!/bin/sh\necho "hook $* $PWD" >> "$CALLS"\n')
    hook.chmod(0o755)
    mounts = root / "mounts"
    loaded = root / "kexec_loaded"
    launcher = (project / "scripts/region1/r1-boot.sh").read_text()
    launcher = launcher.replace("/etc/init.d/kexec", str(hook)).replace(
        "/sys/kernel/kexec_loaded", str(loaded)).replace("/proc/mounts", str(mounts))
    launcher = "\n".join("hook_hash=" + hashlib.sha256(hook.read_bytes()).hexdigest()
                         if line.startswith("hook_hash=") else line for line in launcher.splitlines())
    script = root / "launcher"
    script.write_text(launcher + "\n")
    terminal, console = pty.openpty()

    def run(status=0,mode="maint"):
        calls.write_text("")
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"], CALLS=str(calls),
                   SSH_CONNECTION="", LOAD_STATUS=str(status))
        return subprocess.run(["sh", str(script), mode], stdin=console, capture_output=True,
                              env=env).returncode, calls.read_text().splitlines()

    try:
        mounts.write_text("/dev/ps3da1 /disk vfat ro 0 0\n/dev/sda1 /mnt vfat ro 0 0\n")
        loaded.write_text("1\n")
        result, trace = run()
        assert result == 0 and len(trace) == 2 and trace[0].startswith("load -l ")
        assert "cell.r1=maint" in trace[0] and trace[1] == "hook stop /"
        assert run(mode="full") == (1, [])
        full = []
        for name in ("r1-full-zImage", "r1-full.gz"):
            (boot / name).write_bytes(name.encode())
            full.append(f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n")
        (boot / "FULL.SHA256").write_text("".join(full))
        assert run() == (1, [])
        result, trace = run(mode="full")
        assert not result and len(trace)==2 and "r1-full-zImage --initrd=./r1-full.gz" in trace[0]
        assert "cell.r1=dedicated ps3disk.otheros_rw=0 ps3disk.region1_window=0 ps3disk.region1_full=1" in trace[0]
        (boot / "r1-full.gz").write_bytes(b"bad")
        assert run(mode="full") == (1, [])
        (boot / "FULL.SHA256").unlink()
        result, trace = run(status=1)
        assert result != 0 and len(trace) == 1 and trace[0].startswith("load -l ")
        loaded.write_text("0\n")
        result, trace = run()
        assert result != 0 and len(trace) == 1 and trace[0].startswith("load -l ")
        mounts.write_text("/dev/ps3da1 /disk vfat rw,relatime 0 0\n")
        assert run() == (1, [])
        mounts.write_text("")
        hook.write_text(hook.read_text() + "# changed\n")
        assert run() == (1, [])
    finally:
        os.close(terminal)
        os.close(console)
print("PASS: verified load before the platform stop hook; unsafe handoffs refused")
