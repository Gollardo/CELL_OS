/* A02-03. One calling inference thread plus one persistent helper.
 * Same rows4 kernel in each half. Both barriers are publication points. */
#include <pthread.h>
#if defined(CELL_VMX) && defined(__ALTIVEC__)
#include "vmx4.h"
#else
#define matmul rows4_kernel
#include "rows4.h"
#undef matmul
#endif

#ifdef CELL_CLASS8
#include "class8.h"
#endif

#ifdef CELL_BATCH
static void batch_rows(float *out,float *x,float *w,int n,int rows,int stride,int count);
#endif

static struct {
#ifdef CELL_BATCH
    int positions,stride;
#endif
#ifdef CELL_CLASS8
    int classifier;
#endif
    pthread_barrier_t launch, done;
    pthread_t tid;
    int running, stop;
    int cols, rows;
    float *out, *x, *w;
#ifdef CELL_GROUP_QKV
    int kv_rows;
    float *k, *v, *wk, *wv;
#endif
} team;

static void barrier(pthread_barrier_t *b) {
    int r = pthread_barrier_wait(b);
    if (r && r!=PTHREAD_BARRIER_SERIAL_THREAD) abort();
}

static void *second_half(void *unused) {
    (void)unused;
    for (;;) {
        barrier(&team.launch);
        if (team.stop) return NULL;
#ifdef CELL_BATCH
        if (team.positions) batch_rows(team.out,team.x,team.w,team.cols,team.rows,team.stride,team.positions);
        else
#endif
#ifdef CELL_CLASS8
        if (team.classifier)
            rows8_kernel(team.out,team.x,team.w,team.cols,team.rows);
        else
#endif
            rows4_kernel(team.out,team.x,team.w,team.cols,team.rows);
#ifdef CELL_GROUP_QKV
        if (team.kv_rows) {
            rows4_kernel(team.k, team.x, team.wk, team.cols, team.kv_rows);
            rows4_kernel(team.v, team.x, team.wv, team.cols, team.kv_rows);
        }
#endif
        barrier(&team.done);
    }
}

static void finish_team(void) {
    team.stop=1;
    barrier(&team.launch);
    if (pthread_join(team.tid,NULL) || pthread_barrier_destroy(&team.launch)
        || pthread_barrier_destroy(&team.done)) abort();
}

static void start_team(void) {
    pthread_attr_t attr;
    if (pthread_barrier_init(&team.launch,NULL,2) || pthread_barrier_init(&team.done,NULL,2)
        || pthread_attr_init(&attr) || pthread_attr_setstacksize(&attr,256*1024)
        || pthread_create(&team.tid,&attr,second_half,NULL)
        || pthread_attr_destroy(&attr) || atexit(finish_team)) abort();
    team.running=1;
}

void matmul(float *out, float *x, float *w, int n, int d) {
    if (d<8) {
        rows4_kernel(out,x,w,n,d);
        return;
    }
    if (!team.running) start_team();
    int split = (d/8)*4;
#ifdef CELL_GROUP_QKV
    team.kv_rows=0;
#endif
    team.cols=n;
    team.rows=d-split;
    team.out=out+split;
    team.x=x;
    team.w=w+(size_t)split*n;
    barrier(&team.launch);
#ifdef CELL_BATCH
    if (team.positions) batch_rows(out,x,w,n,split,team.stride,team.positions);
    else
#endif
#ifdef CELL_CLASS8
    if (team.classifier) rows8_kernel(out,x,w,n,split);
    else
#endif
        rows4_kernel(out,x,w,n,split);
    barrier(&team.done);
}

#ifdef CELL_CLASS8
/* The inference caller sets this flag before the launch barrier. Both
 * halves finish before it is cleared. Other GEMVs stay on rows4. */
static void classifier8(float *out,float *x,float *w,int n,int d) {
    team.classifier=1;
    matmul(out,x,w,n,d);
    team.classifier=0;
}
#endif
