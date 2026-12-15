"""Build an isolated PPE executable on this Mac with the local Docker engine.

The builder image is prepared separately with no project context. This phase
uses no bind mounts, no model files, a read-only root and no network.
"""
import argparse
import hashlib
import io
from pathlib import Path
import re
import subprocess as sp
import tarfile

ROOT=Path(__file__).resolve().parents[2]
IMAGE="cell-ai-qwen-local:q07-15"
PROGRAM="d7a2e47493a652c314592cd3f44ab39091b096c1e506ad3464ab8fadf25e2da4"
WORKER="209b9851c812abda38cd43631e40274143a36be6c7b20ce0fa28570e321707ac"
OUTPUT=("stream","stream.compiler","stream.elf","stream.asm","quad.asm","test_quad","test_quad.sha256")
SOURCE=("qwen/build.sh","qwen/main.c","qwen/spu_head.h","qwen/classify.s","qwen/expand.h",
        "qwen/stream/build.sh","qwen/stream/quad_build.sh",
        "experiments/rows4.h","experiments/smt.h","experiments/vmx4.h","experiments/class8.h",
        "experiments/spu/engine.h","experiments/spu/worker.s","experiments/spu/dot.inc",
        "tests/prefill.c","tests/quad.c","tests/lanes.c","tests/prefix.c","tests/rsx.c","tests/rank.c")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def sources(revision=None):
    files={name:ROOT/name for name in SOURCE}
    for pattern in ("*.h","*.inc"):
        for p in (ROOT/"qwen/stream").glob(pattern):
            files[str(p.relative_to(ROOT))]=p
    data={}
    if revision:
        if not re.fullmatch(r"[a-f0-9]{7,40}",revision):
            raise ValueError("specify a local commit hash")
        commit=sp.check_output(["git","rev-parse","--verify",revision+"^{commit}"],cwd=ROOT,text=True).strip()
        paths=sp.check_output(["git","ls-tree","-r","--name-only",commit,"--",
                               "experiments","tests","qwen"],cwd=ROOT,text=True).splitlines()
        for name in paths:
            if name in SOURCE or re.fullmatch(r"qwen/stream/[A-Za-z0-9_]+\.(?:inc|h)",name):
                data[name]=sp.check_output(["git","show",commit+":"+name],cwd=ROOT)
        files={}
    for name in ("model_index.h","layout.h","input.ids"):
        files[name]=ROOT/"build/qstream"/name
    for name,path in sorted(files.items()):
        if path.resolve()!=path or not path.is_file() or path.stat().st_size>1048576:
            raise ValueError(f"invalid source path {name}")
        data[name]=path.read_bytes()
    return data


def package(files):
    stream=io.BytesIO()
    with tarfile.open(fileobj=stream,mode="w",format=tarfile.USTAR_FORMAT) as tar:
        for name,blob in files.items():
            entry=tarfile.TarInfo(name)
            entry.size=len(blob)
            entry.mode=0o600
            tar.addfile(entry,io.BytesIO(blob))
    return stream.getvalue()


def extract(blob,files):
    with tarfile.open(mode="r:",fileobj=io.BytesIO(blob)) as tar:
        if sorted(tar.getnames())!=sorted(OUTPUT):
            raise ValueError("unexpected build outputs")
        result={}
        for name in OUTPUT:
            info=tar.getmember(name)
            if not info.isfile() or not 1<=info.size<=16<<20:
                raise ValueError(f"invalid artifact {name}")
            result[name]=tar.extractfile(info).read()
    manifest=result["stream.compiler"].decode().splitlines()
    flags=set(manifest[3].split())
    if not {"-mcpu=cell","-mno-vsx","-mbig-endian","-mabi=elfv1","-DCELL_UPLINK",
            "-ffp-contract=off","-fno-fast-math","-DCELL_PACKED=2"}<=flags:
        raise ValueError("unexpected target")
    expected={name:sha(content) for name,content in files.items()}
    expected.update(stream=sha(result["stream"]),quick_image=PROGRAM,image=WORKER)
    seen=set()
    for line in manifest[4:]:
        digest,name=line.split()
        if expected.get(name)!=digest or name in seen:
            raise ValueError(f"manifest mismatch {name}")
        seen.add(name)
    if not {"stream","image","quick_image","qwen/main.c","layout.h","model_index.h"}<=seen:
        raise ValueError("incomplete build manifest")
    if result["test_quad.sha256"].decode().strip()!=sha(result["test_quad"])+"  test_quad":
        raise ValueError("unexpected SPU tester")
    if not result["stream"].startswith(b"\x7fELF\x02\x02"):
        raise ValueError("wrong binary class or byte order")
    if re.search(rb"\s(lxv|stxv|lxs|stxs|xx|xv|xs|mfvs|mtvs)[a-z0-9.]*\s",result["stream.asm"]):
        raise ValueError("unexpected vector instruction")
    return result


def isolated_command():
    socket=Path.home()/".docker/run/docker.sock"
    if not socket.is_socket():
        raise ValueError("start the local Docker engine")
    return ["docker","--host","unix://"+str(socket),"run","--rm","-i","--pull=never",
             "--platform","linux/amd64","--network","none","--read-only","--cap-drop=ALL",
             "--security-opt","no-new-privileges","--user","65534:65534","--cpus","2",
             "--memory","768m","--pids-limit","128","--tmpfs","/work:rw,nosuid,nodev,mode=1777,size=160m",
             "--tmpfs","/tmp:rw,noexec,nosuid,nodev,mode=1777,size=96m",IMAGE]


def build(phase,variant,revision=None):
    if not re.fullmatch(r"q[0-9]{3}(?:-[a-z0-9]+)?",phase) or not re.fullmatch(r"packed-[a-z0-9-]+",variant):
        raise ValueError("invalid output label")
    directory=ROOT/"build"/phase/variant
    if directory.resolve()!=directory:
        raise ValueError("output must be inside build")
    command=isolated_command()+[
             "bash","-euo","pipefail","-c",
             'umask 077; tar -xf - --no-same-owner; bash qwen/stream/build.sh /opt/spu live "$1" >&2; '
             'tar -cf - '+" ".join(OUTPUT),"build",variant]
    files=sources(revision)
    result=extract(sp.check_output(command,input=package(files),timeout=240),files)
    directory.mkdir(parents=True,exist_ok=True)
    for name in OUTPUT:
        dest=directory/name
        if dest.exists() and dest.read_bytes()!=result[name]:
            raise FileExistsError(f"preserve previous artifacts in {directory}, choose another label")
    for name in OUTPUT:
        dest=directory/name
        if not dest.exists():
            with dest.open("xb") as f:
                f.write(result[name])
    print("verified",phase,variant,sha(result["stream"]))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("phase")
    p.add_argument("variant")
    p.add_argument("--revision",help="read the identified commit without checking out files")
    args=p.parse_args()
    build(args.phase,args.variant,args.revision)
