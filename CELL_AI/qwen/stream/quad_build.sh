# Rebuild quick_image with the extra mailbox operation. The original
# image in this temporary build directory has already passed its hash.
tools=$1
defs=(--defsym QWEN_QUAD=1)
hash=d740fb4558f0568c5afd3c87687436ef406344b3526a0c88592edd9006bacda3
if [[ ${2:-} == packed* ]]; then
    defs+=(--defsym QWEN_PACKED=1)
    hash=d7a2e47493a652c314592cd3f44ab39091b096c1e506ad3464ab8fadf25e2da4
fi
"$tools/gas/as-new" "${defs[@]}" -o quad.o qwen/classify.s
"$tools/binutils/objdump" -dr quad.o > quad.asm
if grep -q R_SPU quad.asm; then exit 1; fi
"$tools/binutils/objcopy" -O binary -j .text quad.o quick_image
echo "$hash  quick_image" | sha256sum -c - >&2
python3 - <<'PY'
from pathlib import Path
with open("image.h","w") as header:
    for name in ("image","quick_image"):
        data=",".join(map(str,Path(name).read_bytes()))
        print("static const unsigned char "+name+"[]={"+data+"};",file=header)
PY
