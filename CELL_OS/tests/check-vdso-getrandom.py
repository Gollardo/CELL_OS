"""Check the direct ELFv1 calls in the PS3 vDSO embedded in the release kernel."""
from pathlib import Path
import re
import subprocess
import sys

build, kernel = map(Path, sys.argv[1:])
vdso = build / "vdso64.so.dbg"
caller = build / "vgetrandom-64.o"
prefix = "powerpc64-linux-gnu-"
helper = "__arch_chacha20_blocks_nostack"
function = ".__c_kernel_getrandom"


def output(tool, *args):
    return subprocess.check_output([prefix + tool, *args], text=True)


def address(elf, name):
    symbols = output("nm", "-n", elf).splitlines()
    for line in symbols:
        fields = line.split()
        if len(fields) == 3 and fields[2] == name and fields[1].lower() == "t":
            return int(fields[0], 16)
    raise SystemExit(f"{elf}: missing text symbol {name}")


if vdso.read_bytes() not in kernel.read_bytes():
    raise SystemExit("linked vDSO differs from the payload in vmlinux")

# Relocations name the intended callee. Verify every corresponding instruction
# in the final executable, after the linker has consumed those relocations.
relocs = output("objdump", "-r", "-j", ".text", caller)
offsets = [int(off, 16) for off in re.findall(
    rf"^([0-9a-f]+)\s+R_PPC64_REL24\s+\.{helper}$", relocs, re.M)]
if not offsets:
    raise SystemExit("no ELFv1 helper call sites found")
dest = address(vdso, helper)
delta = address(vdso, function) - address(caller, function)
disasm = output("objdump", "-d", "--no-show-raw-insn", vdso)
branches = {int(pc, 16): int(target, 16) for pc, target in re.findall(
    r"^\s*([0-9a-f]+):\s+bl\s+([0-9a-f]+)\s+<", disasm, re.M)}
for off in offsets:
    pc = delta + off
    if branches.get(pc) != dest:
        raise SystemExit(f"bad vDSO call at {pc:#x}: got {branches.get(pc)!r}, expected {dest:#x}")
print(f"Verified {len(offsets)} getrandom calls to the ChaCha20 entry at {dest:#x} in the embedded PS3 vDSO.")
