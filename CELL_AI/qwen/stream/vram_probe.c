/* Q08-02. Exercise only this process's anonymous, read-only mapping.
 * No raw devices, no kernel changes and no model or SPU image. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr,"VRAM check %d: %s (%d)\n",__LINE__,#x,errno); exit(2); } } while(0)
static double tick(void) {
    struct timespec now;
    CHECK(!clock_gettime(CLOCK_MONOTONIC,&now));
    return now.tv_sec+now.tv_nsec*1e-9;
}
#define CELL_METER
#include "guard.h"
#include "keeper.h"
#include "rsx.h"

enum { PAGE=4096, BLOCK=256*1024, SIZE=16*1024*1024, PAGES=SIZE/PAGE,
       SLICE=64*1024, STEPS=SIZE/SLICE, TOUCH=0, BULK=1, LINEAR=2, STRIDED=3, TYPES=4, ROUNDS=5 };

static int piece(int mode,int j) {
    CHECK(j>=0 && j<STEPS && mode>=TOUCH && mode<=STRIDED);
    if (mode!=STRIDED) return j;
    /* Four passes over the buffer, one 64 KiB slice per 256 KiB block. */
    return (j%(SIZE/BLOCK))*(BLOCK/SLICE)+j/(SIZE/BLOCK);
}

static uint32_t word(uint32_t n) {
    return n*UINT32_C(2654435761)+UINT32_C(0x61c8864f);
}

static void check_geometry(void) {
    for (int mode=0;mode<TYPES;mode++) {
        unsigned char visits[STEPS]={0};
        for (int j=0;j<STEPS;j++) {
            int k=piece(mode,j);
            CHECK(k>=0 && k<STEPS && !visits[k]++);
            CHECK((k*SLICE)%PAGE==0 && (k+1)*SLICE<=SIZE);
        }
        for (int i=0;i<STEPS;i++) CHECK(visits[i]==1);
    }
    CHECK((uint32_t)(SIZE/4)*4==SIZE && PAGES==4096);
    CHECK(word(1)==0 && word(2)!=word(3));
}

static int resident_pages(void *p) {
    unsigned char state[PAGES];
    CHECK(!mincore(p,SIZE,state));
    int n=0;
    for (int i=0;i<PAGES;i++) n+=(state[i]&1);
    return n;
}

static double evict(void *p) {
    double start=tick();
    CHECK(!madvise(p,SIZE,MADV_PAGEOUT));
    return tick()-start;
}

static void read_pages(const unsigned char *p,int mode) {
    if (mode==TOUCH) {
        const volatile unsigned char *input=p;
        for (int i=0;i<SIZE;i+=PAGE) (void)input[i];
    } else if (mode==BULK) {
        for (int i=0;i<SIZE;i+=1024*1024)
            CHECK(!madvise((void *)(p+i),1024*1024,MADV_POPULATE_READ));
    } else {
        for (int j=0;j<STEPS;j++)
            CHECK(!madvise((void *)(p+piece(mode,j)*SLICE),SLICE,MADV_POPULATE_READ));
    }
}

static void measure(void *data,int round,int mode) {
    int before=resident_pages(data);
    CHECK(!admit(0,1));
    struct Usage a=latest;
    struct TaskIO first=io_delta();
    struct RsxCounters c=rsx_sample();
    double start=tick();
    read_pages(data,mode);
    double elapsed=tick()-start;
    struct RsxCounters d=rsx_sample();
    struct TaskIO last=io_delta();
    require_guard();
    struct Usage b=latest;
    int after=resident_pages(data);
    const uint32_t *p=data;
    for (unsigned j=0;j<SIZE/4;j++) CHECK(p[j]==word(j));
    double pageout=evict(data);
    require_guard();
    struct RsxCounters diff=rsx_difference(c,d);
    CHECK(after==PAGES && b.in>=a.in && b.out>=a.out && last.read>=first.read);
    total_steps++;
    printf("{\"round\":%d,\"mode\":%d,\"before\":%d,\"after\":%d,"
           "\"seconds\":%.9f,\"pageout\":%.9f,\"hits\":%u,\"misses\":%u,"
           "\"swapin\":%ld,\"swapout\":%ld,\"read\":%llu,\"verified\":%d}\n",
           round,mode,before,after,elapsed,pageout,diff.hits,diff.misses,
           b.in-a.in,b.out-a.out,last.read-first.read,SIZE);
    stats("account","ok");
}

int main(int argc,char **argv) {
    check_geometry();
    if (argc==2 && !strcmp(argv[1],"--check-geometry")) {
        puts("Coverage, 16 MiB extents and four access orders OK");
        return 0;
    }
#ifndef __powerpc64__
    CHECK(0 && "hardware only");
#endif
    CHECK(argc==1 && sysconf(_SC_PAGESIZE)==PAGE);
    max_steps=ROUNDS*TYPES;
    deadline=tick()+30;
    read_limit=8*MIB;
    write_limit=8*MIB;
    allowed=0;
    io_base=task_io();
    initial=sample();
    min_avail=initial.avail;
    require_guard();
    CHECK(initial.avail>=125000 && initial.vram<24576 && initial.zram==0);
    uint32_t *data=mmap(NULL,SIZE,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    CHECK(data!=MAP_FAILED);
    for (unsigned j=0;j<SIZE/4;j++) data[j]=word(j);
    CHECK(!mprotect(data,SIZE,PROT_READ));
    require_guard();
    (void)evict(data);
    require_guard();
    keep_entries(36);
    require_guard();
    stats("ready","ok");
    for (int r=0;r<ROUNDS;r++)
        for (int i=0;i<TYPES;i++) measure(data,r,(i+r)%TYPES);
    release_entries();
    CHECK(!munmap(data,SIZE));
    require_guard();
    stats("end","ok");
    return 0;
}
