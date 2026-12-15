/* Check the advice paths and completion events in the Linux container.
 * No disk, no swap pressure, no PS3. Initial reads use anonymous zero pages. */
#define _GNU_SOURCE
#define CELL_WARM
#define CHECK(v) do { if (!(v)) {fprintf(stderr,"line %d %s (%d)\n",__LINE__,#v,errno); exit(2);} } while (0)
#define MIB UINT64_C(1048576)
#include <errno.h>
#include <pthread.h>
#include <semaphore.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include "layout.h"
static unsigned char *arena;
static unsigned paged=192*MIB;
static sem_t complete;
static void wait_sem(sem_t *s) {
    while (sem_wait(s)<0) CHECK(errno==EINTR);
}
#include "qwen/stream/prefetch.h"
#include "qwen/stream/lead.h"

static void *read_blocks(void *unused) {
    (void)unused;
    lead_reader();
    return NULL;
}

int main(void) {
    const char *names[]={"touch","will","populate","will-populate","will-touch"};
    CHECK(!sem_init(&credit,0,0) && !sem_init(&complete,0,0));
    CHECK(parse_warm("write")==-1);
    lead_mib=parse_lead("6");
    for (int k=0;k<5;k++) {
        warm_mode=parse_warm(names[k]);
        CHECK(warm_mode==k);
        arena=mmap(NULL,paged,PROT_READ,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
        CHECK(arena!=MAP_FAILED);
        touched=(struct TouchStats){0};
        granted=received=0;
        lead_grant(0);
        pthread_t thread;
        CHECK(!pthread_create(&thread,NULL,read_blocks,NULL));
        for (unsigned i=0;i<PARTS;i++) {
            const struct Part *p=layout+i;
            lead_wait(p->off[0],p->size[0]);
            lead_grant(p->off[0]+p->size[0]);
        }
        check_warm();
        CHECK(!pthread_join(thread,NULL));
        CHECK(!munmap(arena,paged));
        CHECK(sem_trywait(&credit)<0 && errno==EAGAIN);
        CHECK(sem_trywait(&complete)<0 && errno==EAGAIN);
        printf("%s %u %u %u\n",names[k],touched.pages,warmed.will,warmed.populate);
    }
    CHECK(!sem_destroy(&complete) && !sem_destroy(&credit));
    return 0;
}
