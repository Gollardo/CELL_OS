"""Decode the CELL read-only acquisition format and model disk extents in sectors."""
import hashlib
import json
import re
import struct

MAX = (1 << 64) - 1
ALIGN = 2048                 # 1 MiB in the supported 512-byte profile
PROFILE = "CECH-2508B/JTP-001/NOR/Evilnat-4.93-CEX"
MAGIC = (0x0FACE0FF, 0xDEADFACE)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def number(value):
    if not re.fullmatch(r"[0-9]{1,20}", value) or int(value) > MAX:
        raise ValueError("invalid unsigned 64-bit number")
    return int(value)


def flag(value):
    if value not in ("0", "1"):
        raise ValueError("expected a bit")
    return value == "1"


def end(start, count):
    if count <= 0 or start < 0 or start > MAX or count > MAX - start:
        raise ValueError("invalid or overflowing sector range")
    return start + count


def decode_label(raw):
    if len(raw) != 4096:
        raise ValueError("incomplete 4096-byte disklabel acquisition")
    if struct.unpack_from(">QQ", raw, 16) != MAGIC:
        return None
    slots = []
    for slot in range(8):
        offset = 48 + slot * 144
        start, count = struct.unpack_from(">QQ", raw, offset)
        acl = []
        for index in range(8):
            laid, rights = struct.unpack_from(">QQ", raw, offset + 16 * (index + 1))
            if laid or rights:
                acl.append(dict(entry=index, principal=f"{laid:016x}", rights=f"{rights:016x}"))
        if start or count or acl:
            slots.append(dict(slot=slot, start=start, count=count, acl=acl))
    return slots


def fields(line, length):
    if len(line) != length:
        raise ValueError("invalid acquisition record")
    return line


def parse(capture):
    if len(capture) > 65536:
        raise ValueError("oversized acquisition")
    lines = capture.decode("ascii").splitlines()
    if not lines or lines[-1] != "END":
        raise ValueError("incomplete acquisition")
    regions, probes, catalog, singleton = {}, {}, [], {}
    raw = None
    for line in lines[:-1]:
        tag, *row = line.split()
        if tag in ("SYSTEM", "PARENT", "LABEL", "DEVICE"):
            if tag in singleton:
                raise ValueError("duplicate " + tag)
            singleton[tag] = row
        if tag == "REGION":
            name, idx, rid, start, count, write, ro, size, logical, physical = fields(row, 10)
            if name in regions or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
                raise ValueError("duplicate or invalid block name")
            regions[name] = dict(name=name, index=number(idx), id=number(rid), start=number(start),
                                 count=number(count), driver_write=flag(write), ro=flag(ro),
                                 linux_sectors=number(size), logical=number(logical),
                                 physical=number(physical), accessible=True)
        elif tag == "PROBE":
            name, rc, fs, pt = fields(row, 4)
            if name in probes:
                raise ValueError("duplicate signature probe")
            probes[name] = dict(rc=number(rc), filesystem=None if fs == "-" else fs,
                                partition_table=None if pt == "-" else pt)
        elif tag == "CATALOG":
            idx, rid, start, count, accessible = fields(row, 5)
            catalog.append(dict(index=number(idx), id=number(rid), start=number(start),
                                count=number(count), accessible=flag(accessible)))
        elif tag not in ("SYSTEM", "PARENT", "LABEL", "DEVICE"):
            raise ValueError("unknown acquisition record")
    if not regions or set(regions) != set(probes):
        raise ValueError("incomplete region probes")
    kernel, fw, boot, opt_in = fields(singleton.get("SYSTEM", []), 4)
    if boot not in ("usb", "other") or opt_in not in ("Y", "N"):
        raise ValueError("invalid boot evidence")
    parent, = fields(singleton.get("PARENT", []), 1)
    device = None
    if "DEVICE" in singleton:
        bus, dev, block, capacity, total = map(number, fields(singleton["DEVICE"], 5))
        device = dict(bus_id=bus, device_id=dev, sector_bytes=block,
                      ata_sectors=capacity, region_count=total)
    if "LABEL" in singleton:
        value, = fields(singleton["LABEL"], 1)
        raw = bytes.fromhex(value)
    slots = None if raw is None else decode_label(raw)
    for name, region in regions.items():
        region["probe"] = probes[name]
        region["matching_slots"] = [s["slot"] for s in slots or []
                                    if (s["start"], s["count"]) == (region["start"], region["count"])]
    snapshot = dict(format="cell-storage/1", kernel=kernel, firmware=fw, boot=boot,
                    otheros_rw=opt_in, linux_parent=parent, device=device, catalog=catalog,
                    regions=list(regions.values()), slots=slots, label_sha256=digest(raw) if raw else None)
    return snapshot, raw


def layout(snapshot):
    """Check independent maps separately. Exact cross-map matches describe a single extent."""
    reasons = []
    rows = snapshot["regions"]
    whole = [r for r in rows if r["index"] == r["id"] == r["start"] == 0]
    if len(whole) != 1:
        return None, ["whole-disk view missing or ambiguous"]
    whole = whole[0]
    capacity = whole["count"]
    if capacity > MAX // 512:
        reasons.append("disk byte size exceeds u64")
    if capacity < 8:
        reasons.append("disk too short for metadata")
    slots = snapshot["slots"]
    if slots is None:
        reasons.append("PS3 disklabel unavailable or magic mismatch")
    if any(r["logical"] != 512 or r["linux_sectors"] != r["count"] or
           r["physical"] < 512 or r["physical"] & (r["physical"] - 1) for r in rows):
        reasons.append("sector geometry mismatch")
    if any(r["driver_write"] or not r["ro"] for r in rows) or snapshot["otheros_rw"] != "N":
        reasons.append("capture requires read-only driver and block devices")
    if snapshot["boot"] != "usb":
        reasons.append("USB boot unconfirmed")
    if len({r["index"] for r in rows}) != len(rows) or len({r["id"] for r in rows}) != len(rows):
        reasons.append("duplicate region identity")
    device = snapshot["device"]
    catalog = snapshot["catalog"]
    if device is None:
        reasons.append("LV1 device ID, ATA capacity and full repository catalog unavailable")
    else:
        if device["sector_bytes"] != 512 or device["ata_sectors"] != capacity:
            reasons.append("ATA capacity or device sector size mismatch")
        if sorted(r["index"] for r in catalog) != list(range(len(catalog))) or len(catalog) != device["region_count"]:
            reasons.append("repository indices or count mismatch")
        if len({r["id"] for r in catalog}) != len(catalog):
            reasons.append("duplicate repository region ID")
        keys = ("index", "id", "start", "count", "accessible")
        if {tuple(r[k] for k in keys) for r in rows} != {
                tuple(r[k] for k in keys) for r in catalog if r["accessible"]}:
            reasons.append("accessible repository entries disagree with block views")
    if catalog and not device:
        reasons.append("catalog without device identity")
    independent = [r for r in (catalog or rows) if r["index"] != whole["index"]]
    for group in (slots or [], independent):
        last = 8
        for r in sorted(group, key=lambda x: x["start"]):
            try:
                stop = end(r["start"], r["count"])
            except ValueError as exc:
                reasons.append(str(exc))
                continue
            if r["start"] < last or stop > capacity:
                reasons.append("overlap with metadata/independent extent or outside disk")
            last = max(last, stop)
    for r in independent:
        if sum((s["start"], s["count"]) == (r["start"], r["count"]) for s in slots or []) != 1:
            reasons.append("repository extent has no unique physical slot match")
    if any(not s["acl"] for s in slots or []):
        reasons.append("missing on-disk ACL evidence")
    return whole, list(dict.fromkeys(reasons))


def make_plan(snap, mode, profile, size_mib, reserved):
    if mode not in ("usb", "dual-boot", "linux-dedicated"):
        raise ValueError("unknown planner mode")
    if type(size_mib) is not int or not 1 <= size_mib <= MAX // ALIGN:
        raise ValueError("invalid size in MiB")
    if reserved is not None:
        if len(reserved) != 2 or any(type(n) is not int for n in reserved):
            raise ValueError("invalid laboratory reservation")
        end(*reserved)
    if reserved and mode != "dual-boot":
        raise ValueError("a laboratory reservation is only supported for dual-boot")
    whole, issues = layout(snap)
    inputs = dict(mode=mode, profile=profile, size_mib=size_mib, reserved=reserved)
    plan = dict(format="cell-storage-plan/1", snapshot=digest(canonical(snap)), inputs=inputs,
                status="blocked", issues=issues, proposed=[], real_changes=[])
    if whole and snap["slots"] is not None:
        # Gaps include reserved padding. Only report an interval complement if
        # the physical records are bounded, positive and mutually disjoint.
        cursor = 0
        gaps = []
        for slot in sorted(snap["slots"], key=lambda s: s["start"]):
            if not (cursor <= slot["start"] < whole["count"] and
                    0 < slot["count"] <= whole["count"] - slot["start"]):
                break
            if slot["start"] > cursor:
                gaps.append([cursor, slot["start"] - cursor])
            cursor = slot["start"] + slot["count"]
        else:
            if cursor < whole["count"]:
                gaps.append([cursor, whole["count"] - cursor])
            plan["outside_slots_start_count"] = gaps
    if mode == "usb":
        plan["status"] = "usb-only"
        return plan
    plan["hardware_gates"] = ["independently verified board and CFW",
                              "tested same-console rollback with the original HDD intact",
                              "owner review of protected extents, ACL and boot dependencies"]
    if profile != PROFILE or snap["firmware"] != "4.9.3":
        issues.append("board/CFW declaration or observed firmware outside supported profile")
    slots = snap["slots"] or []
    rows = [r for r in snap["regions"] if r is not whole]
    # Profile requires the hidden 256 MiB extent and independently probed UFS/cache.
    hidden = [s for s in slots if s["start"] == 8 and s["count"] == 524288
              and not any(s["slot"] in r["matching_slots"] for r in rows)]
    ufs = [r for r in rows if r["probe"] == dict(rc=0, filesystem="ufs", partition_table=None)]
    fat = [r for r in rows if r["probe"] == dict(rc=0, filesystem="vfat", partition_table=None)]
    if not (len(hidden) == len(ufs) == len(fat) == 1 and len(rows) == 2 and len(slots) == 3):
        issues.append("expected protected flash, UFS and FAT layout unconfirmed")
    if snap["catalog"] and any(not r["accessible"] for r in snap["catalog"]):
        issues.append("repository contains an inaccessible extent requiring separate review")
    if mode == "dual-boot" and reserved is None:
        issues.append("no independently reserved interval for OtherOS")
    if mode == "linux-dedicated":
        plan["stage01_install"] = "incompatible: the current writer and initramfs require confirmed OtherOS region 3"
        plan["lv1_table_edits"] = []
        if len(ufs) == 1 and len(ufs[0]["matching_slots"]) == 1:
            target = ufs[0]
            plan["existing_ufs"] = dict(index=target["index"], guest_id=target["id"],
                                        label_slot=target["matching_slots"][0],
                                        start=target["start"], count=target["count"])
    else:
        plan["stage01_install"] = "unverified: future target must be catalog index 3, guest ID 3, after regions 1 and 2"
    if issues:
        return plan
    if mode == "dual-boot":
        start, count = reserved
        stop = end(start, count)
        if start < 8 or stop > whole["count"] or any(
                start < end(s["start"], s["count"]) and s["start"] < stop for s in slots):
            issues.append("laboratory reservation intersects protected data or exceeds disk")
            return plan
    else:
        # What-if: sacrifice exactly the independently matched UFS extent; all
        # other slots and gaps (including unknown metadata) remain protected.
        start, count = ufs[0]["start"], ufs[0]["count"]
        stop = end(start, count)
    aligned = ((start + ALIGN - 1) // ALIGN) * ALIGN
    available = stop // ALIGN * ALIGN - aligned
    requested = size_mib * ALIGN
    if available < requested or aligned > MAX:
        issues.append("insufficient aligned extent")
        return plan
    count = requested if mode == "dual-boot" else available
    if any((aligned * 512) % r["physical"] or (count * 512) % r["physical"]
           for r in snap["regions"]):
        issues.append("candidate incompatible with physical-sector alignment")
        return plan
    if mode == "linux-dedicated":
        # Keep the existing LV1 extent and ACL. Only model a partition inside it.
        plan["proposed"].append(dict(action="replace-ufs-contents-in-simulation",
                                     slot=ufs[0]["matching_slots"][0], start=start, count=ufs[0]["count"]))
        plan["proposed"].append(dict(action="model-linux-root-inside-existing-region",
                                     start=aligned, relative_start=aligned - start, count=count))
    if mode == "dual-boot":
        plan["proposed"].append(dict(action="model-otheros-extent", start=aligned, count=count))
        by_index = sorted(rows, key=lambda row: row["index"])
        expected = [(1, 1), (2, 2)]
        if ([(r["index"], r["id"]) for r in by_index] != expected or
                by_index[1]["start"] < end(by_index[0]["start"], by_index[0]["count"]) or
                aligned < end(by_index[1]["start"], by_index[1]["count"])):
            plan["stage01_install"] = "incompatible: proposed region order or guest IDs fail the current kernel write policy"
    plan["status"] = "simulation-only"
    return plan
