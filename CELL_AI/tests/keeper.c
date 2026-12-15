/* Measure anonymous MADV_PAGEOUT of immutable data, with and without
 * an untouched second mapping. No model, persistent storage or SPU needed. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#define CHECK(v) do { if (!(v)) {fprintf(stderr,"failed at %d: %s (%d)\n",__LINE__,#v,errno); exit(2);} } while (0)
static double tick(void) {
    struct timespec t;
    CHECK(!clock_gettime(CLOCK_MONOTONIC,&t));
    return t.tv_sec+1e-9*t.tv_nsec;
}
#include "qwen/stream/guard.h"
#include "qwen/stream/keeper.h"
enum { PAGES=2048, PAGE=4096, WIDTH=PAGE/4, SIZE=PAGES*PAGE };
static uint32_t pattern(unsigned i) {
    return (i+1)*UINT32_C(2654435761) ^ UINT32_C(0xabc12347);
}

static void evict(void *base) {
    for (int i=0;i<SIZE;i+=2*MIB) {
        CHECK(madvise((char *)base+i,2*MIB,MADV_PAGEOUT)==0);
    }
}

static void run_pass(int index,int keep,unsigned reserve) {
    uint32_t *p=mmap(NULL,SIZE,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    CHECK(p!=MAP_FAILED);
    for (unsigned i=0;i<SIZE/4;i++) p[i]=pattern(i);
    CHECK(!mprotect(p,SIZE,PROT_READ));
    require_guard();
    evict(p);
    if (keep) keep_entries(45);
    require_guard();
    for (int r=0;r<3;r++) {
        struct Usage from=latest;
        double t=tick();
        for (unsigned i=0;i<SIZE/4;i++) CHECK(p[i]==pattern(i));
        double t1=tick();
        evict(p);
        double t2=tick();
        require_guard();
        printf("{\"event\":\"pass\",\"reserve\":%u,\"index\":%d,\"keep\":%d,\"n\":%d,"
               "\"read_s\":%.9f,\"evict_s\":%.9f,\"swapin\":%ld,\"swapout\":%ld,"
               "\"avail\":%ld,\"vram\":%ld}\n",reserve,index,keep,r,t1-t,t2-t1,
               latest.in-from.in,latest.out-from.out,latest.avail,latest.vram);
        fflush(stdout);
    }
    if (keep) release_entries();
    CHECK(munmap(p,SIZE)==0);
    require_guard();
}

int main(void) {
    deadline=tick()+35;
    read_limit=8*MIB;
    write_limit=8*MIB;
    initial=sample();
    min_avail=initial.avail;
    CHECK(sysconf(_SC_PAGESIZE)==PAGE && initial.avail>=125000 && initial.zram==0 && initial.vram<24576);
    require_guard();
    /* A real 192 MiB window crosses vm_swap_full(). Hold 0, 160, 164
     * and 176 MiB of untouched anonymous swap while repeating the probe.
     * Allocate only four additional MiB at a time. Never use a disk file. */
    unsigned targets[]={0,160,164,176};
    const size_t len=176*MIB;
    unsigned char *filler=mmap(NULL,len,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    CHECK(filler!=MAP_FAILED);
    unsigned used=0;
    for (unsigned j=0;j<sizeof targets/sizeof *targets;j++) {
        while (used<targets[j]) {
            require_guard();
            unsigned char *next=filler+used*MIB;
            memset(next,used+1,4*MIB);
            CHECK(!mprotect(next,4*MIB,PROT_READ));
            CHECK(!madvise(next,4*MIB,MADV_PAGEOUT));
            used+=4;
            require_guard();
        }
        for (int i=0;i<5;i++) {
            run_pass(i,i%2,used);
            run_pass(i,1-i%2,used);
        }
    }
    CHECK(!munmap(filler,len));
    require_guard();
    CHECK(keeper==0 && keeper_pipe<0);
    stats("end","ok");
    return 0;
}
