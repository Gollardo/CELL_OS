"""Compile the real dispatch, submission and geometry checks against a recording LV1 stub."""
from pathlib import Path
import subprocess
import sys
import tempfile

source = Path(sys.argv[1]).read_text()


def function(signature):
    start = source.index(signature)
    return source[start:source.index("\n}", start) + 2]


prelude = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
typedef uint64_t u64;
typedef int blk_status_t;
enum { REQ_OP_READ, REQ_OP_WRITE, REQ_OP_FLUSH,
       REQ_OP_DISCARD, REQ_OP_WRITE_ZEROES, REQ_OP_SECURE_ERASE, REQ_OP_DRV_OUT };
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define BOUNCE_SIZE 65536
#define blk_rq_bytes(r) ((r)->len * 512 + (r)->extra)
#define BLK_STS_IOERR 1
#define BLK_STS_OK 0
#define CELL_R1_SECTORS (1ULL << 23)
#define req_op(r) ((r)->op)
#define rq_data_dir(r) ((r)->op == REQ_OP_WRITE)
#define blk_rq_pos(r) ((r)->pos)
#define blk_rq_sectors(r) ((r)->len)
#define dev_dbg(...) ((void)0)
#define dev_err(...) ((void)0)
#define blk_dump_rq_flags(...) ((void)0)
struct queue { void *queuedata; };
struct request { struct queue *q; unsigned op; u64 pos, len, extra; };
struct extent { unsigned id; u64 start, size; };
struct ps3_storage_device {
    unsigned num_regions; u64 blk_size, accessible_regions;
    struct extent regions[4];
    struct { unsigned dev_id; } sbd;
    u64 bounce_lpar, tag;
};
struct ps3disk_region { unsigned index; bool writable, window; };
struct ps3disk_private { unsigned blocking_factor; struct request *req; };
static struct ps3disk_private priv_data = {1, 0};
static bool otheros_rw, region1_window = true;
static int writes, flushes;
static unsigned sent_id;
static u64 sent_pos, sent_count;
#define ps3_system_bus_get_drvdata(p) (&priv_data)
#define ps3disk_scatter_gather(...) ((void)0)
#define lv1_storage_read(...) 0
#define lv1_storage_write(dev,id,start,count,flags,addr,tag) \
    (writes++, sent_id=(id), sent_pos=(start), sent_count=(count), 0)
#define ps3disk_submit_flush_request(...) (flushes++, BLK_STS_OK)
"""
body = r"""
static int exercise(bool entire) {
    const u64 expected=entire ? 620423840ULL : 8388608ULL;
    writes=flushes=0;
#ifdef CELL_R1_FULL_SECTORS
    region1_full=entire; region1_window=!entire;
    assert(ps3disk_r1_limit()==expected);
#endif
    const u64 cap = 625142448;
    struct ps3_storage_device d = {3,512,7,{{0,0,625142448},{1,524304,620423840},{2,620948152,4194296}}};
    assert(ps3disk_confirmed_window(&d,cap));
#ifdef CELL_R1_FULL_SECTORS
    region1_full=region1_window=false;
    assert(!ps3disk_r1_limit() && !ps3disk_confirmed_window(&d,cap));
    region1_full=region1_window=true;
    assert(!ps3disk_r1_limit() && !ps3disk_confirmed_window(&d,cap));
    region1_full=entire; region1_window=!entire;
    assert(ps3disk_window_io(REQ_OP_WRITE,1,8388608,1)==entire);
    assert(!ps3disk_window_io(REQ_OP_WRITE,1,expected-2,UINT64_MAX));
    assert(!ps3disk_window_io(REQ_OP_WRITE,1,UINT64_MAX,1));
    assert(!ps3disk_window_io(REQ_OP_WRITE,1,0,expected+1));
    assert(!ps3disk_window_io(REQ_OP_WRITE,1,0,0));
#else
    region1_window=false; assert(!ps3disk_confirmed_window(&d,cap)); region1_window=true;
#endif
    otheros_rw=true; assert(!ps3disk_confirmed_window(&d,cap)); otheros_rw=false;
    assert(!ps3disk_confirmed_window(&d,cap-1));
    for (unsigned i=0; i<3; i++) {
        struct ps3_storage_device v=d;
        v.regions[i].id++; assert(!ps3disk_confirmed_window(&v,cap));
        v=d; v.regions[i].start++; assert(!ps3disk_confirmed_window(&v,cap));
        v=d; v.regions[i].size--; assert(!ps3disk_confirmed_window(&v,cap));
    }
    d.accessible_regions=3; assert(!ps3disk_confirmed_window(&d,cap)); d.accessible_regions=7;
    d.num_regions=4; assert(!ps3disk_confirmed_window(&d,cap)); d.num_regions=3;
    d.blk_size=4096; assert(!ps3disk_confirmed_window(&d,cap)); d.blk_size=512;
    struct ps3disk_region w={1,true,true};
    struct queue q={&w};
    struct request r={&q,REQ_OP_WRITE,0,1};
    const struct {u64 start,len; bool accept;} cases[]={
        {0,1,true},{0,128,true},{0,129,false},{0,expected,false},{expected-1,1,true},
        {0,0,false},{expected-1,2,false},{expected,1,false},
        {1,UINT64_MAX,false},{UINT64_MAX,2,false},{UINT64_MAX-8,20,false}};
    for(unsigned i=0;i<ARRAY_SIZE(cases);i++) {
        writes=0; r.pos=cases[i].start; r.len=cases[i].len;
        assert((ps3disk_do_request(&d,&r)==0)==cases[i].accept);
        assert(writes==(int)cases[i].accept);
        if(writes) assert(sent_id==1 && sent_pos==r.pos && sent_count==r.len);
    }
    assert(ps3disk_window_io(REQ_OP_WRITE,1,0,expected));
    r.pos=0; r.len=1; writes=0;
    r.extra=1; assert(ps3disk_do_request(&d,&r)!=0); r.extra=0;
    priv_data.blocking_factor=2; assert(ps3disk_do_request(&d,&r)!=0); priv_data.blocking_factor=1;
    for(unsigned op=REQ_OP_DISCARD;op<256;op++) {
        r.op=op; assert(ps3disk_do_request(&d,&r)!=0);
    }
    assert(writes==0 && flushes==0);
    r.op=REQ_OP_FLUSH; assert(ps3disk_do_request(&d,&r)==0 && flushes==1);
    r.op=REQ_OP_WRITE; w.writable=false; assert(ps3disk_do_request(&d,&r)!=0);
    r.op=REQ_OP_FLUSH; assert(ps3disk_do_request(&d,&r)!=0 && flushes==1);
    r.op=REQ_OP_WRITE; w.writable=true;
    for(unsigned i=0;i<3;i+=2) {
        w.index=i; w.window=true; assert(ps3disk_do_request(&d,&r)!=0);
        w.window=false; assert(ps3disk_do_request(&d,&r)!=0);
    }
    assert(writes==0);
    w.index=1; w.window=true; r.op=REQ_OP_READ; r.pos=expected;
    assert(ps3disk_do_request(&d,&r)!=0);
    w.index=1; r.op=REQ_OP_WRITE; r.pos=expected-128; r.len=128;
    assert(ps3disk_do_request(&d,&r)==0 && writes==1);
    assert(sent_pos+sent_count==expected && sent_id==1);
    r.pos++; assert(ps3disk_do_request(&d,&r)!=0 && writes==1);
    d.regions[1].id=0; r.pos=0;
    assert(ps3disk_do_request(&d,&r)!=0 && writes==1);
#ifdef CELL_R1_FULL_SECTORS
    d.regions[1].id=1;
    region1_full=region1_window=true;
    assert(ps3disk_do_request(&d,&r)!=0 && writes==1);
    region1_full=region1_window=false;
    assert(ps3disk_do_request(&d,&r)!=0 && writes==1);
#endif
    return 0;
}
int main(void) {
    assert(!exercise(false));
#ifdef CELL_R1_FULL_SECTORS
    assert(!exercise(true));
#endif
    return 0;
}
"""
full = "static u64 ps3disk_r1_limit" in source
if full:
    limit = function("static u64 ps3disk_r1_limit")
    assert "#define CELL_R1_FULL_SECTORS 620423840ULL" in source
    assert "verified = identified && !region1_window && !region1_full &&" in source
    assert "module_param(region1_full, bool, 0444);" in source
    prelude += "\n#define CELL_R1_FULL_SECTORS 620423840ULL\nstatic bool region1_full;\n" + limit + "\n"
for needle in ("#define CELL_R1_SECTORS (1ULL << 23)", "priv->blocking_factor = 1;",
               "verified = identified && !region1_window &&", "r->window = window && i == 1;",
               "r->writable = r->window || (verified && i == 3);",
               "gendisk->flags |= GENHD_FL_NO_PART;",
               "set_capacity(gendisk, ps3disk_r1_limit());" if full else "set_capacity(gendisk, CELL_R1_SECTORS);"):
    assert needle in source, needle
harness = prelude + "\n".join(function(s) for s in (
    "static bool ps3disk_confirmed_window", "static bool ps3disk_window_io",
    "static blk_status_t ps3disk_submit_request_sg", "static blk_status_t ps3disk_do_request")) + body
with tempfile.TemporaryDirectory() as name:
    path = Path(name)
    (path / "test.c").write_text(harness)
    subprocess.run(["cc", "-Wall", "-Wextra", "-Werror", "-Wno-unused-variable",
                    "-Wno-missing-field-initializers", str(path / "test.c"), "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
print("PASS: actual geometry, request dispatch, LV1 ID/LBAs, flush, unknown ops and u64 boundaries")
