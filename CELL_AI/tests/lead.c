/* Exercise both sides of Q07-11 in Linux with the exact packed tensor
 * boundaries, no model bytes and no real swap or device I/O. */
#include <errno.h>
#include <pthread.h>
#include <semaphore.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "layout.h"
#define CHECK(v) do { if (!(v)) {fprintf(stderr,"line %d %s\n",__LINE__,#v); exit(2);} } while (0)
#define MIB UINT64_C(1048576)
static unsigned paged=192*MIB,next_chunk;
static sem_t complete;

static void wait_sem(sem_t *s) {
    while (sem_wait(s)<0) CHECK(errno==EINTR);
}

static void warm_pages(unsigned start,unsigned end) {
    CHECK(start==next_chunk*MIB && end==start+MIB && end<=paged);
    next_chunk++;
}

#include "qwen/stream/lead.h"

static void *helper(void *unused) {
    (void)unused;
    lead_reader();
    return NULL;
}

static void run(int lead) {
    lead_mib=lead;
    granted=received=next_chunk=0;
    lead_grant(0);
    pthread_t thread;
    CHECK(!pthread_create(&thread,NULL,helper,NULL));
    unsigned pos=0,peak=0;
    for (unsigned i=0;i<PARTS;i++) {
        unsigned n=layout[i].size[0];
        CHECK(pos==layout[i].off[0] && n>0 && n<=3*MIB);
        if (pos<paged) {
            unsigned chunks=(pos+n+MIB-1)/MIB-pos/MIB;
            if (peak<chunks) peak=chunks;
            CHECK(chunks<=4 && granted<=pos/MIB+(unsigned)lead);
        }
        lead_wait(pos,n);
        pos+=n;
        CHECK(received*MIB>=pos || received*MIB==paged);
        lead_grant(pos);
    }
    CHECK(pos==file_bytes[0] && granted==192 && received==192);
    CHECK(!pthread_join(thread,NULL) && next_chunk==192);
    CHECK(sem_trywait(&credit)<0 && errno==EAGAIN);
    CHECK(sem_trywait(&complete)<0 && errno==EAGAIN);
    CHECK(peak==4);
}

int main(void) {
    CHECK(!sem_init(&credit,0,0) && !sem_init(&complete,0,0));
    CHECK(parse_lead("0")<0 && parse_lead("2")<0 && parse_lead("13")<0);
    for (int i=0;i<5;i++) {
        run(parse_lead("4"));
        run(parse_lead("6"));
        run(parse_lead("8"));
        run(parse_lead("12"));
    }
    CHECK(!sem_destroy(&complete) && !sem_destroy(&credit));
    printf("lead OK, %u parts, %u x 1 MiB, 20 traversals\n",PARTS,next_chunk);
    return 0;
}
