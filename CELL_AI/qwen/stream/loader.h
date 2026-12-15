#include <pthread.h>
#include <semaphore.h>
#include <sys/mman.h>
#include "layout.h"
#include "guard.h"
#include "kernel.h"

enum { SERIAL,PIPELINE,RESIDENT };
static int fmt,policy,part;
static unsigned char second[2*MAXW] ALIGNED;
static unsigned char *arena;
static pthread_t reader;
static sem_t request,complete;
static int job;
static double pageout_time;
static unsigned recycled;
static unsigned paged=192u*1024*1024;
static int ahead,in_flight;
#include "prefetch.h"

/* Only read complete page starts belonging to this range. Earlier partial
 * pages belong to the previous tensor and are already being consumed. */
static void touch_pages(unsigned start,unsigned end) {
    CHECK(arena && end<=file_bytes[fmt]);
    const volatile unsigned char *p=arena;
    for (unsigned i=(start+4095u)&~4095u;i<end;i+=4096) (void)p[i];
}

static void read_at(unsigned char *dst,unsigned start,unsigned size) {
    CHECK((uint64_t)start+size<=file_bytes[fmt]);
    for (unsigned done=0;done<size;) {
        ssize_t got=fd==STDIN_FILENO?read(fd,dst+done,size-done):
                    pread(fd,dst+done,size-done,(off_t)start+done);
        if (got<0 && errno==EINTR) continue;
        CHECK(got>0);
        done+=(unsigned)got;
    }
}

#ifdef CELL_RECYCLE
#include "recycle.h"
#endif

static void pageout(unsigned end) {
    if (!arena || recycled>=paged) return;
    if (end>paged) end=paged;
    end-=end%4096;
    if (end<=recycled) return;
#ifdef CELL_RECYCLE
    if (end<paged && end-recycled<recycle_mib*MIB) {
        if (end>=guard_mark+2*MIB) recycle_guard(end);
        return;
    }
    if (recycle_peak<end-recycled) recycle_peak=end-recycled;
    recycle_calls++;
#else
    if (end<paged && end-recycled<2*MIB) return;
#endif
    double start=tick();
#ifdef MADV_PAGEOUT
    CHECK(madvise(arena+recycled,end-recycled,MADV_PAGEOUT)==0);
#else
    CHECK(0 && "no pageout support");
#endif
    recycled=end;
    pageout_time+=tick()-start;
#ifdef CELL_RECYCLE
    recycle_guard(end);
#else
    require_guard();
#endif
}

static void fill_arena(void) {
    CHECK(fmt==0 && file_bytes[fmt]>paged && sysconf(_SC_PAGESIZE)==4096);
    CHECK(initial.avail>=125000 && initial.vram<24576 && initial.zram==0);
    int inbound=fd==STDIN_FILENO;
    CHECK(!admit(inbound?0:file_bytes[fmt],0));
    arena=mmap(NULL,file_bytes[fmt],PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    CHECK(arena!=MAP_FAILED);
    for (unsigned i=0;i<file_bytes[fmt];) {
        unsigned n=file_bytes[fmt]-i;
        if (n>4*MIB) n=4*MIB;
        require_guard();
        read_at(arena+i,i,n);
        if (!inbound) admitted+=n;
        i+=n;
        pageout(i);
    }
    CHECK(!mprotect(arena,file_bytes[fmt],PROT_READ));
    if (fd!=STDIN_FILENO) CHECK(close(fd)==0);
    fd=-1;
    require_guard();
}

static void wait_sem(sem_t *s) {
    while (sem_wait(s)<0) CHECK(errno==EINTR);
}
#ifdef CELL_LEAD
#include "lead.h"
#endif
static unsigned char *slot(int i) { return (i&1)?second:packed; }
static void *read_next(void *unused) {
    (void)unused;
    for (;;) {
        wait_sem(&request);
        int i=job;
        if (i<0) return NULL;
#ifdef CELL_LEAD
        if (i==LEAD_JOB) {
            lead_reader();
            continue;
        }
#endif
        const struct Part *p=layout+i;
        if (arena) {
            unsigned end=p->off[fmt]+p->size[fmt];
            CHECK(end<=file_bytes[fmt]);
            warm_pages(p->off[fmt],end<paged?end:paged);
        } else read_at(slot(i),p->off[fmt],p->size[fmt]);
        CHECK(!sem_post(&complete));
    }
}
static void submit(int i) {
    job=i;
    CHECK(!sem_post(&request));
}
static int row_size(void) {
    return widths[fmt]==16?2*D:D*widths[fmt]/8+D/32;
}

static void embedding(unsigned orig) {
    CHECK(!part && orig>=EMBED_OFFSET && (orig-EMBED_OFFSET)%(D*2)==0);
    unsigned id=(orig-EMBED_OFFSET)/(D*2);
    CHECK(id<V);
    const struct Part *p=layout+HEAD_START+id/CHUNK;
    unsigned encoded=D*widths[fmt]/8;
    unsigned loc=p->off[fmt]+(id%CHUNK)*encoded;
    unsigned sc=p->off[fmt]+p->count*widths[fmt]/8+(id%CHUNK)*(D/32);
    if (arena) {
        memcpy(packed,arena+loc,encoded);
        memcpy(packed+encoded,arena+sc,D/32);
    } else {
        read_at(packed,loc,encoded);
        if (widths[fmt]!=16) read_at(packed+encoded,sc,D/32);
        bytes+=row_size();
    }
}

static void load(unsigned start,int count) {
    double t=tick();
    int idx=part,bits=widths[fmt];
    unsigned char *src=packed;
    if (count==D && start>=EMBED_OFFSET && start<EMBED_OFFSET+2u*V*D) {
        embedding(start);
    } else {
        CHECK(idx<PARTS);
        const struct Part *p=layout+idx;
        CHECK(start==p->orig && (unsigned)count==p->count && p->size[fmt]<=sizeof packed);
        if (!p->matrix) bits=16;
        if (policy==PIPELINE) {
            if (!idx) submit(0);
            wait_sem(&complete);
            src=slot(idx);
            if (idx+1<PARTS) submit(idx+1);
        }
#ifdef CELL_LEAD
        else if (lead_mib) {
            if (!idx) {
                granted=received=0;
                lead_grant(0);
                submit(LEAD_JOB);
            }
            lead_wait(p->off[fmt],p->size[fmt]);
            src=arena+p->off[fmt];
        }
#endif
        else if (arena) {
            if (in_flight) {
                wait_sem(&complete);
                in_flight=0;
            }
            if (ahead && idx+1<PARTS) {
                const struct Part *next=layout+idx+1;
                if (next->off[fmt]<paged && next->size[fmt]>=128*1024) {
                    submit(idx+1);
                    in_flight=1;
                }
            }
            src=arena+p->off[fmt];
        } else {
            read_at(packed,p->off[fmt],p->size[fmt]);
        }
        if (!arena) bytes+=p->size[fmt];
        part++;
    }
    io+=tick()-t;
    t=tick();
#ifdef CELL_PACKED
    /* The compressed copy keeps the DMA source resident independently of
     * the anonymous pages recycled by pageout(). Bias, norms and embeddings
     * continue to use the original PPE path. */
    if (idx!=part && bits==4 && (idx<HEAD_START || CELL_PACKED==2)) {
        CHECK(arena && src!=packed && count>0 && count<=MAXW && !(count%64)
              && layout[idx].size[fmt]==(unsigned)count/64*34);
#ifdef CELL_RANK
        if (ranking.selected && idx>=HEAD_START) {
            CHECK(fmt==0 && count%D==0 && src==arena+layout[idx].off[fmt]);
            rank_copy(&ranking,packed,src,(idx-HEAD_START)*CHUNK,count/D);
        } else
#endif
        memcpy(packed,src,layout[idx].size[fmt]);
    } else
#endif
        unpack_part(src,count,bits);
    unpack+=tick()-t;
#ifdef CELL_LEAD
    if (lead_mib && part!=idx) lead_grant(layout[idx].off[fmt]+layout[idx].size[fmt]);
#endif
    if (arena && part!=idx) pageout(layout[idx].off[fmt]+layout[idx].size[fmt]);
    if (part!=idx && part%16==0) require_guard();
}
