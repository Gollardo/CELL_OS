"""Mac controller for the pinned CELL container and opt-in PS3 measurements."""
import argparse
import hashlib
import io
import ipaddress
import os
import json
from pathlib import Path
import re
import shlex
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "build/accelerator"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
       "-o", "ConnectTimeout=12", "-o", "ServerAliveInterval=20"]
VARIANTS = ["rows4","smt","qkv","vmx","prefetch","stages","values","scores","class8"]


def device_host():
    host=os.environ.get("CELL_PS3_HOST","cell-ai.local")
    if host!="cell-ai.local":
        addr=ipaddress.IPv4Address(host)
        if not any(addr in ipaddress.ip_network(net) for net in
                   ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
            raise ValueError("use a private PS3 address")
    return "cell@"+host


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def receive(host, command, package, dest):
    if dest.exists():
        raise FileExistsError(dest)
    data = subprocess.run([*SSH, host, command], input=package, stdout=subprocess.PIPE,
                          check=True, timeout=2400).stdout
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive:
            if member.isdir():
                continue
            p = Path(member.name)
            if p.is_absolute() or ".." in p.parts or not member.isfile() or member.size > 16*1024**2:
                raise ValueError(member.name)
            target = dest/p
            target.parent.mkdir(exist_ok=True, parents=True)
            with target.open("xb") as file:
                file.write(archive.extractfile(member).read())
            target.chmod(0o700 if member.mode & 0o111 else 0o600)


def build(dest, full, selected):
    rev = git("rev-parse", "HEAD").decode().strip()
    package = git("archive", rev, "scripts", "tests", "src", "experiments", "toolchain")
    script = ("set -eu; d=$(mktemp -d /work/accelerator.XXXXXX); cd \"$d\"; "
              "echo \"$d\" >&2; tar -xf -; bash toolchain/build-accelerator.sh " +
              shlex.join(["full" if full else "quick", *selected]))
    receive("cell-builder", "docker exec -i cell-ai-stage01 bash -ec " + shlex.quote(script),
            package, dest)
    check_build(dest)
    (dest/"source.json").write_text(json.dumps({
        "commit": rev, "archive_sha256": sha(package), "full": full,
        "variants": selected}, indent=2)+"\n")


def check_build(dest, required=()):
    lines = (dest/"manifest.sha256").read_text().splitlines()
    hashes = dict(reversed(line.split()) for line in lines)
    if hashes.get("ref") != (ROOT/"scripts/target.sha256").read_text().split()[0]:
        raise ValueError("baseline changed")
    variants = [v for v in VARIANTS if v in hashes]
    if not set(required).issubset(variants):
        raise ValueError("variant missing from manifest")
    for name in ["ref","profile","measure","micro","trace-ref",*variants,
                 *["trace-"+v for v in variants]]:
        if sha((dest/name).read_bytes()) != hashes[name]:
            raise ValueError("build hash "+name)
    if sha((dest/"reference.logits").read_bytes()) != "6517a103dea5ef89246b391e5af532f9805611fceb4fd8645b32056cd2817113":
        raise ValueError("x86 logits")


def device(folder, mode, variants, dest):
    controller=git("rev-parse","HEAD").decode().strip()
    check_build(folder, variants)
    source = json.loads((folder/"source.json").read_text())
    # Documentation and reports can advance independently of the binaries.
    if any(v not in source["variants"] for v in variants):
        raise ValueError("candidate missing from this build")
    if git("diff","--name-only",source["commit"],controller,"--","scripts","src"):
        raise ValueError("reference changed since compilation")
    if git("diff","--name-only","HEAD","--","scripts","src","experiments","toolchain"):
        raise ValueError("uncommitted source changes")
    if sha(git("archive",source["commit"],"scripts","tests","src","experiments","toolchain"))!=source["archive_sha256"]:
        raise ValueError("build source archive changed")
    if mode=="context":
        names=["measure","replay.checks","context-ref",*["context-"+v for v in variants]]
        if "stages" in variants:
            names.append("trace-stages")
        manifest=dict(reversed(line.split()) for line in (folder/"manifest.sha256").read_text().splitlines())
        for name in names:
            if manifest.get(name)!=sha((folder/name).read_bytes()):
                raise ValueError("context build hash "+name)
        if "stages" in variants:
            names.append("ref-256.sha")
    elif mode=="profile":
        names=["measure","micro","profile"]
    elif mode=="once":
        names=["measure",*variants]
    else:
        names=["measure","trace-ref","ref-256.sha",*variants,*["trace-"+v for v in variants]]
    files = {f:(folder/f).read_bytes() for f in names}
    return deploy(files,controller,mode,variants,dest)


def deploy(files,controller,mode,variants,dest):
    files["device.sh"] = git("show",controller+":toolchain/device.sh")
    target = (ROOT/"scripts/target.sha256").read_text().splitlines()
    files["target.sha256"] = "".join(
        f"{h}  {'bin' if f=='cell' else 'models'}/{f}\n" for h,f in
        (line.split() for line in target)).encode()
    files["correct.sha256"] = (
        "c8c4d642b9f3bce5b0f60e8858ca7116a50b445123344754f2df4bea05753167  ppe.logits\n"
        "b39b60b989f0b62c0169e2b56c5e68b83c8c995dbb0574d66a0802e1ac4c1c97  ppe.txt\n").encode()
    files["package.sha256"] = "".join(f"{sha(b)}  {n}\n" for n,b in files.items()).encode()
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode="w") as archive:
        for name, data in files.items():
            f = tarfile.TarInfo(name)
            f.size, f.mode = len(data), 0o700
            archive.addfile(f, io.BytesIO(data))
    command = """set -eu
umask 077
d=$(mktemp -d /tmp/cell-lab.XXXXXXXX)
trap 'rm -rf -- "$d"' EXIT
cd "$d"
tar -xf -
bash device.sh """ + shlex.join([mode, *variants])
    receive(device_host(), "bash -ec "+shlex.quote(command), payload.getvalue(), dest)
    (dest/"controller.txt").write_text(controller+"\n")
    return ["profile"] if mode=="profile" else ["ref",*variants]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build","baseline","profile","compare","once","context"])
    parser.add_argument("build_name")
    parser.add_argument("--only",nargs="+",choices=VARIANTS,help="build only these additional kernels")
    parser.add_argument("--full", action="store_true", help="include upstream, QEMU and chat tests")
    parser.add_argument("--device", action="store_true", help="allow user-space tests on PS3")
    parser.add_argument("--run", help="unique experiment ID")
    parser.add_argument("--candidate", choices=VARIANTS)
    parser.add_argument("--stable", choices=["ref",*VARIANTS],default="ref")
    args = parser.parse_args()
    for name in (args.build_name,args.run or "run"):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name):
            parser.error("invalid ID")
    folder = LAB/args.build_name
    if args.action == "build":
        build(folder, args.full, list(dict.fromkeys(args.only or VARIANTS)))
        from report import builder
        builder(folder)
        return
    if not args.device or not args.run:
        parser.error("device actions need --device --run ID")
    if args.action=="once":
        if not args.candidate:
            parser.error("choose --candidate")
        dest=folder/args.run
        device(folder,"once",[args.candidate],dest)
        from report import check_metrics, compare, read
        output=dest/("1-"+args.candidate+"-warm")/"ppe"
        compare(folder/"reference",output)
        metrics=read(output.with_suffix(".json"))
        check_metrics(metrics)
        print(output.with_suffix(".txt").read_text())
        print(json.dumps({k:metrics[k] for k in ("decode_tps","ttft_s","wall_s","maxrss_kib")}))
        return
    variants = []
    if args.action in ("compare","context"):
        if not args.candidate or args.candidate == args.stable:
            parser.error("choose a distinct --candidate")
        if args.stable != "ref":
            variants.append(args.stable)
        variants.append(args.candidate)
    dest = folder/args.run
    from report import summarize
    names = device(folder,args.action,variants,dest)
    if args.action=="context":
        from context_report import collect
        collect(folder,dest,names)
    else:
        summarize(folder,dest,names)


if __name__ == "__main__":
    main()
