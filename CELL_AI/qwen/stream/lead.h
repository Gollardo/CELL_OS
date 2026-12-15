/* Q07-11. The helper touches exactly one MiB per credit. Release a new
 * credit only after the current tensor has been copied. At most lead_mib
 * chunks beyond the last consumed whole chunk can have been requested.
 * The last partial tensor may end in the resident suffix. */
enum { LEAD_MIB=192, LEAD_JOB=PARTS };
static int lead_mib;
static unsigned granted,received;
static sem_t credit;

static int parse_lead(const char *s) {
    if (!strcmp(s,"4")) return 4;
    if (!strcmp(s,"6")) return 6;
    if (!strcmp(s,"8")) return 8;
    if (!strcmp(s,"12")) return 12;
    return -1;
}

static void lead_grant(unsigned consumed) {
    unsigned stop=consumed/MIB+lead_mib;
    if (stop>LEAD_MIB) stop=LEAD_MIB;
    while (granted<stop) {
        CHECK(!sem_post(&credit));
        granted++;
    }
}

#ifdef CELL_WARM
#include "warm.h"
#endif

static void lead_reader(void) {
#ifdef CELL_WARM
    struct rusage start;
    CHECK(!getrusage(RUSAGE_THREAD,&start));
    warmed=(struct WarmStats){0};
#endif
    for (unsigned i=0;i<LEAD_MIB;i++) {
        wait_sem(&credit);
#ifdef CELL_WARM
        warm_chunk(i);
        if (i==LEAD_MIB-1) warm_done(&start);
#else
        warm_pages(i*MIB,(i+1)*MIB);
#endif
        CHECK(!sem_post(&complete));
    }
}

static void lead_wait(unsigned start,unsigned size) {
    CHECK(paged==LEAD_MIB*MIB && lead_mib>=4 && lead_mib<=12 && size<=3*MIB);
    unsigned limit=start+size;
    if (limit>paged) limit=paged;
    unsigned required=(limit+MIB-1)/MIB;
    /* At most four 1 MiB chunks cover any packed matrix even on an
     * unaligned start. Abort instead of waiting for a future credit. */
    CHECK(required<=granted);
    while (received<required) {
        wait_sem(&complete);
        received++;
    }
}
