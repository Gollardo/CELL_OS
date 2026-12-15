#!/usr/bin/env python3
"""Exercise acquisition, plans and external backups without a real device."""
import copy
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/cell-storage"
loader = importlib.machinery.SourceFileLoader("storage_cli", str(CLI))
spec = importlib.util.spec_from_loader(loader.name, loader)
cli = importlib.util.module_from_spec(spec)
loader.exec_module(cli)
from storage import ALIGN, MAGIC, MAX, PROFILE, decode_label, end, layout, make_plan, parse


def fixture():
    # Physical slots deliberately differ from both Linux index and LV1 ID.
    raw = bytearray(4096)
    struct.pack_into(">QQ", raw, 16, *MAGIC)
    extents = [(4, 8, 524288), (6, 540001, 4_000_000), (2, 4_600_000, 65536)]
    for slot, start, count in extents:
        struct.pack_into(">QQQQ", raw, 48 + 144 * slot, start, count, 0x1234, 1)
    meta = b"""SYSTEM 6.18.67-cell-ai 4.9.3 usb N
PARENT sb_07
DEVICE 11 17 512 10000000 3
CATALOG 0 0 0 10000000 1
CATALOG 1 77 540001 4000000 1
CATALOG 2 45 4600000 65536 1
REGION strangeC 0 0 0 10000000 0 1 10000000 512 4096
PROBE strangeC 2 - -
REGION strangeB 1 77 540001 4000000 0 1 4000000 512 4096
PROBE strangeB 0 ufs -
REGION strangeA 2 45 4600000 65536 0 1 65536 512 4096
PROBE strangeA 0 vfat -
END
"""
    wire = meta[:-4] + b"LABEL " + raw.hex().encode() + b"\nEND\n"
    snap, _ = parse(wire)
    return snap, meta, bytes(raw)


def plan(snap, mode="linux-dedicated", size=1065, reserved=None):
    return make_plan(snap, mode, PROFILE, size, reserved)


class Geometry(unittest.TestCase):
    def setUp(self):
        self.snap, self.meta, self.raw = fixture()

    def test_namespace_and_acl(self):
        row = self.snap["regions"][1]
        self.assertEqual((row["index"], row["id"], row["matching_slots"]), (1, 77, [6]))
        self.assertEqual(self.snap["device"]["device_id"], 17)
        slot = next(s for s in self.snap["slots"] if s["slot"] == 6)
        self.assertEqual(slot["acl"][0]["rights"], "0000000000000001")
        self.assertFalse(any(4 in r["matching_slots"] for r in self.snap["regions"]))

    def test_whole_disk_overlap_is_expected(self):
        self.assertEqual(layout(self.snap)[1], [])
        self.assertEqual(plan(self.snap, "usb")["real_changes"], [])

    def test_dual_boot_only_with_explicit_simulated_reservation(self):
        self.assertEqual(plan(self.snap, "dual-boot")["status"], "blocked")
        proposal = plan(self.snap, "dual-boot", 32, [5_000_001, 100000])
        self.assertEqual(proposal["status"], "simulation-only")
        self.assertEqual(proposal["proposed"][0]["count"], 32 * ALIGN)
        self.assertEqual(proposal["proposed"][0]["start"] % ALIGN, 0)
        self.assertEqual(proposal["real_changes"], [])

    def test_dual_rejects_protected_extents_bounds_and_short_ranges(self):
        for start, count in ((0, 2048), (2048, 4096), (540001, 4000000),
                             (4600000, 8192), (9999999, 2), (530001, 2000)):
            with self.subTest(start=start):
                self.assertEqual(plan(self.snap, "dual-boot", 1, [start, count])["status"], "blocked")

    def test_dedicated_only_retires_confirmed_ufs_in_simulation(self):
        p = plan(self.snap)
        self.assertEqual(p["status"], "simulation-only")
        old, new = p["proposed"]
        self.assertEqual(old["slot"], 6)
        self.assertEqual(p["lv1_table_edits"], [])
        self.assertEqual(p["existing_ufs"]["guest_id"], 77)
        self.assertEqual(new["action"], "model-linux-root-inside-existing-region")
        self.assertEqual(new["relative_start"] + old["start"], new["start"])
        self.assertGreaterEqual(new["start"], old["start"])
        self.assertLessEqual(end(new["start"], new["count"]), end(old["start"], old["count"]))
        self.assertLess(old["count"] - new["count"], 2 * ALIGN)
        self.assertEqual(p["real_changes"], [])
        self.assertTrue(p["stage01_install"].startswith("incompatible"))

    def test_negative_overflow_zero(self):
        for args in ((-1, 4), (0, 0), (MAX, 1), (MAX - 2, 4)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                end(*args)
        for size in (-1, 0, MAX, True):
            with self.subTest(size=size), self.assertRaises(ValueError):
                plan(self.snap, size=size)
        self.assertEqual(end(MAX - 1, 1), MAX)

    def test_modified_evidence_blocks_internal_simulation(self):
        trials = [
            ("device", "ata_sectors", 8), ("regions.0", "count", MAX), ("regions.1", "logical", 4096),
            ("regions.1", "physical", 1536), ("regions.1", "linux_sectors", 128),
            ("regions.1", "ro", False), ("regions.1", "driver_write", True),
            ("regions.1", "id", 45), ("catalog.1", "start", 10),
            ("catalog.1", "index", 0), ("catalog.2", "accessible", False),
            ("slots.1", "start", 0), ("slots.1", "count", MAX),
            ("slots.1", "acl", []), ("regions.1.probe", "filesystem", "ext4"),
            ("regions.1.probe", "rc", 8), ("regions.1.probe", "partition_table", "gpt"),
            ("", "firmware", "4.9.2"), ("", "otheros_rw", "Y"), ("", "boot", "other"),
            ("", "device", None), ("", "slots", None)]
        for path, key, value in trials:
            s = copy.deepcopy(self.snap)
            node = s
            for part in filter(None, path.split(".")):
                node = node[int(part)] if isinstance(node, list) else node[part]
            node[key] = value
            with self.subTest(path=path, key=key):
                self.assertEqual(plan(s)["status"], "blocked")
        self.assertEqual(make_plan(self.snap, "linux-dedicated", "NAND", 1, None)["status"], "blocked")

    def test_inaccessible_catalog_is_not_an_acl(self):
        self.snap["catalog"].append(dict(index=3, id=900, start=8, count=524288, accessible=False))
        self.snap["device"]["region_count"] = 4
        self.assertIn("inaccessible extent", " ".join(plan(self.snap)["issues"]))

    def test_overlapping_independent_slots(self):
        self.snap["slots"].append(dict(slot=7, start=1000, count=2048, acl=[1]))
        self.assertEqual(plan(self.snap)["status"], "blocked")

    def test_invalid_wire_or_disklabel(self):
        for wire in (self.meta[:-4], self.meta.replace(b" 77 ", b" -1 "),
                     self.meta.replace(b"PROBE strangeB", b"PROBE strangeA"),
                     self.meta.replace(b"END", b"DEVICE 0 1 2 3 4\nEND")):
            with self.subTest(), self.assertRaises(ValueError):
                parse(wire)
        with self.assertRaises(ValueError):
            decode_label(self.raw[:-1])
        self.assertIsNone(decode_label(self.raw[:16] + bytes(16) + self.raw[32:]))


class Backup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.path = self.base / "backup"
        self.args = SimpleNamespace(directory=self.path, ssh="synthetic", identity=None)
        self.capture = fixture()

    def save(self):
        with patch.object(cli, "acquire", return_value=self.capture) as fetch:
            cli.save(self.args)
        self.assertEqual(fetch.call_count, 2)

    def command(self, *args):
        return subprocess.run([sys.executable, CLI, *args], capture_output=True)

    def test_double_read_and_roundtrip(self):
        self.save()
        self.assertEqual(cli.bundle(self.path), self.capture[0])
        self.assertEqual(self.command("inspect", "--snapshot", self.path).returncode, 0)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(ValueError):
            cli.save(self.args)

    def test_changing_read_publishes_nothing(self):
        with patch.object(cli, "acquire", side_effect=[self.capture, (None, b"", None)]):
            with self.assertRaises(ValueError):
                cli.save(self.args)
        self.assertFalse(self.path.exists())

    def test_tampered_backup(self):
        self.save()
        (self.path / "disklabel.bin").write_bytes(bytes(4096))
        self.assertNotEqual(self.command("inspect", "--snapshot", self.path).returncode, 0)

    def test_snapshot_bound_plan_and_tamper(self):
        self.save()
        p = self.command("plan", "--snapshot", self.path, "--mode", "linux-dedicated", "--profile", PROFILE)
        self.assertEqual(p.returncode, 0, p.stderr)
        path = self.base / "plan.json"
        path.write_bytes(p.stdout)
        self.assertEqual(self.command("validate", "--snapshot", self.path, path).returncode, 0)
        for key, value in (("real_changes", ["write"]), ("snapshot", "another"), ("status", "ready")):
            doc = json.loads(p.stdout)
            doc[key] = value
            path.write_text(json.dumps(doc))
            self.assertNotEqual(self.command("validate", "--snapshot", self.path, path).returncode, 0)

    def test_blocked_plan_validation(self):
        self.save()
        p = self.command("plan", "--snapshot", self.path, "--mode", "dual-boot", "--profile", PROFILE)
        self.assertEqual(p.returncode, 2)
        path = self.base / "plan"
        path.write_bytes(p.stdout)
        v = self.command("validate", "--snapshot", self.path, path)
        self.assertEqual(v.returncode, 2)
        self.assertTrue(json.loads(v.stdout)["verified"])

    def test_metadata_rollback_on_regular_copy(self):
        self.save()
        disk = self.base / "synthetic-hdd"
        before = self.capture[2] + b"protected data" * 1000
        disk.write_bytes(before)
        with disk.open("r+b") as f:
            f.write(bytes(4096))
            f.seek(0)
            f.write((self.path / "disklabel.bin").read_bytes())
        self.assertEqual(disk.read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
