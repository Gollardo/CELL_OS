/* Only linked into private generation and shadow-check executables.
 * The final classifier has no recurrent state, so we can replay the
 * same hidden vectors on PPE and SPUs and compare every output. */
#include "model.h"
#define now spu_time_ns
#include "engine.h"
#undef now
#define SPU_GENERATION
enum { TILES_TOTAL=VOCAB/ROWS };
_Static_assert(VOCAB%ROWS==0 && (SPU_COUNT>=1 && SPU_COUNT<=6),"projection ABI");
#include "direct.h"

static Worker pool[SPU_COUNT];
static int calls;
#ifdef TRACE
static float shadow[VOCAB];
static double largest, total_error;
static int above, changed, top_errors, worst_position;
static uint64_t digest=UINT64_C(14695981039346656037);
#endif
static void begin_offload(Transformer *t) {
    map_matrix(t);
#ifdef SPU_SCHEDULE
    open_stream(pool,SPU_COUNT,0,3);
#else
    open_stream(pool,SPU_COUNT,0,SPU_PHASE==8?2:0);
#endif
}
static void project_output(float *x,float *dst) {
#ifdef SPU_SCHEDULE
    scheduled(pool,SPU_COUNT,x,dst,SPU_SCHEDULE,NULL);
#else
    project_stream(pool,SPU_COUNT,x,dst);
#endif
}
static void offload(float *dst,float *x,float *w,int n,int rows) {
    REQUIRE(n==WIDTH && rows==VOCAB && w==(float *)weights_base+7 && calls<256);
#ifdef TRACE
    classifier8(dst,x,w,n,rows);
    project_output(x,shadow);
    int target=0,predicted=0;
    for (int i=0;i<VOCAB;i++) {
        REQUIRE(isfinite(dst[i]) && isfinite(shadow[i]));
        double e=fabs((double)dst[i]-shadow[i]);
        if (e>largest) { largest=e; worst_position=calls; }
        total_error+=e;
        above+=e>0.0001;
        changed+=e>0;
        if (dst[i]>dst[target]) target=i;
        if (shadow[i]>shadow[predicted]) predicted=i;
        uint32_t bits;
        memcpy(&bits,shadow+i,4);
        digest=(digest^bits)*UINT64_C(1099511628211);
        for (int k=1;k<4;k++) REQUIRE(output.logits[i][k]==shadow[i]);
    }
    top_errors+=target!=predicted;
#else
    project_output(x,dst);
#endif
    check_stream();
    calls++;
}
static void end_offload(void) {
    stop_workers(pool,SPU_COUNT);
#ifdef TRACE
    REQUIRE(calls==256);
    fprintf(stderr,"{\"positions\":%d,\"workers\":%d,\"logits\":%d,\"max_abs\":%.12g,"
            "\"mean_abs\":%.12g,\"above_0_0001\":%d,\"different\":%d,\"worst_position\":%d,"
            "\"argmax_errors\":%d,\"digest\":\"%016llx\"}\n",
            calls,SPU_COUNT,calls*VOCAB,largest,total_error/(calls*VOCAB),
            above,changed,worst_position,top_errors,(unsigned long long)digest);
#elif !defined(SPU_REPLAY)
    REQUIRE(calls==68);
#else
    REQUIRE(calls==256);
#endif
}
