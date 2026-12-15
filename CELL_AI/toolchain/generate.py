"""Build private include trees from reviewed upstream anchors. Never edit src/."""
from pathlib import Path
import hashlib
import sys

kind = sys.argv[1]
VMX = ("vmx","prefetch","stages","values","scores","class8")
src = Path("build/llama2.c/run.c").read_bytes()
expected = Path("scripts/upstream.sha256").read_text().split()[0]
if hashlib.sha256(src).hexdigest() != expected:
    raise SystemExit("unreviewed run.c")
code = src.decode()
dest = Path("build") / "accel" / kind
dest.mkdir(parents=True, exist_ok=True)


def insert(anchor, extra, before=False):
    global code
    if code.count(anchor) != 1:
        raise ValueError(anchor)
    code = code.replace(anchor, extra + anchor if before else anchor + extra)


if kind == "profile":
    insert("float* forward(", '#include "probe.h"\n', True)
    insert("int token, int pos) {", "\n    begin_probe();")
    for slot, anchor in enumerate([
        "// forward all the layers", "// key and value point", "// RoPE relative",
        "// multihead attention.", "// final matmul to get the output of the attention",
        "// residual connection back into x\n        for (int i = 0; i < dim; i++) {\n            x[i] += s->xb2[i];",
        "// Now for FFN", "// SwiGLU non-linearity", "// final matmul to get the output of the ffn",
        "// residual connection\n",
    ]):
        insert(anchor, f"tick({slot});\n        ", True)
    insert("x[i] += s->xb[i];\n        }", "\n        tick(10);")
    insert("// classifier into logits", "tick(10);\n    ", True)
    insert("return s->logits;", "tick(11);\n    ", True)
elif kind in ("rows4","smt","qkv",*VMX):
    start = code.index("void matmul(")
    end = code.index("float* forward(", start)
    header = '#define CELL_VMX\n#include "qkv.h"' if kind in VMX else f'#include "{kind}.h"'
    if kind=="prefetch":
        header = '#define CELL_PREFETCH\n#define CELL_VMX\n#include "qkv.h"'
    if kind=="class8":
        header = '#define CELL_CLASS8\n'+header
        site="matmul(s->logits, x, w->wcls, p->dim, p->vocab_size);"
        if code.count(site)!=1:
            raise ValueError("classifier site")
        code=code.replace(site,site.replace("matmul(","classifier8("))
    code = code[:start] + header + "\n\n" + code[end:]
    if kind in ("qkv",*VMX):
        original = """matmul(s->q, s->xb, w->wq + l*dim*dim, dim, dim);
        matmul(s->k, s->xb, w->wk + l*dim*kv_dim, dim, kv_dim);
        matmul(s->v, s->xb, w->wv + l*dim*kv_dim, dim, kv_dim);"""
        if code.count(original) != 1:
            raise ValueError("QKV projection sites")
        code = code.replace(original, """matmul_qkv(s->q, s->k, s->v, s->xb,
                   w->wq + l*dim*dim, w->wk + l*dim*kv_dim,
                   w->wv + l*dim*kv_dim, dim, kv_dim);""")
    if kind in ("scores","class8"):
        insert("float* forward(", '#include "scores4.h"\n', True)
        begin=code.index("// iterate over all timesteps, including the current one")
        end=code.index("// softmax the scores",begin)
        code=code[:begin]+"""scores4(att,q,s->key_cache+loff+(h/kv_mul)*head_size,
                    pos+1,head_size,kv_dim);

            """+code[end:]
    if kind in ("values","scores","class8"):
        insert("float* forward(", '#include "weighted.h"\n', True)
        begin=code.index("// weighted sum of the values")
        end=code.index("\n        }\n\n        // final matmul to get the output of the attention",begin)
        code=code[:begin]+"""weighted_values(s->xb+h*head_size,att,
                            s->value_cache+loff+(h/kv_mul)*head_size,
                            pos+1,head_size,kv_dim);"""+code[end:]
    if kind=="stages":
        insert("float* forward(", '#include "window_probe.h"\n', True)
        insert("int token, int pos) {", "\n    start_window(pos);")
        for anchor, stage in [
            ("// qkv matmuls", "OTHER"), ("// RoPE relative", "DENSE"),
            ("// multihead attention.", "OTHER"),
            ("// softmax the scores", "SCORES"),
            ("// weighted sum of the values", "SOFTMAX"),
            ("// residual connection back into x", "DENSE"),
            ("// Now for FFN", "OTHER"), ("// SwiGLU non-linearity", "DENSE"),
            ("// final matmul to get the output of the ffn", "OTHER"),
            ("// residual connection\n", "DENSE"),
            ("// classifier into logits", "OTHER"), ("return s->logits;", "CLASSIFIER"),
        ]:
            insert(anchor, f"stage_tick({stage});\n        ", True)
        insert("xb[i] += a * v[i];\n                }\n            }",
               "\n            stage_tick(VALUES);")
elif kind != "ref":
    raise ValueError(kind)

insert("float* forward(", """
#ifdef TRACE
static void observe(const float *, int);
#endif
""", True)
insert("x[i] += s->xb[i];\n        }", """
#ifdef TRACE
        observe(x, dim);
        observe(s->k, kv_dim);
        observe(s->v, kv_dim);
#endif
""")
(dest / "run.c").write_text(code)
