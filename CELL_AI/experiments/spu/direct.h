/* A03-05: either one aligned copy or direct reads of the pinned model.
 * No general-purpose addresses or lengths are taken from the command line. */
#ifndef CELL_WINDOW32
static void window32(const void *p,size_t bytes) {
    uintptr_t base=(uintptr_t)p;
    REQUIRE(!(base&127) && bytes && bytes-1<=UINT32_MAX-(uint32_t)base);
}
#endif
enum { MATRIX_BYTES=VOCAB*WIDTH*sizeof(float), STREAM_WIDTH=64 };
_Static_assert(MATRIX_BYTES==36864000,"matrix ABI");
#if SPU_PHASE == 5
_Static_assert(sizeof(direct_image)==344,"direct ABI");
static void *packed;
#else
_Static_assert(sizeof(mapped_image)==384,"mapped ABI");
#endif
static void *weights_base;
static float input[WIDTH] __attribute__((aligned(128)));
static struct {
    uint32_t first[32];
    float logits[VOCAB][4];
    uint32_t last[32];
} output __attribute__((aligned(128)));

#if SPU_PHASE == 5
static void pack_matrix(const float *w) {
    uint64_t start=now();
    REQUIRE(!posix_memalign(&packed,128,MATRIX_BYTES));
    window32(packed,MATRIX_BYTES);
    memcpy(packed,w,MATRIX_BYTES);
    __sync_synchronize();
    uint64_t ns=now()-start;
    REQUIRE(!memcmp(packed,w,MATRIX_BYTES));
    fprintf(stderr,"Packed %u bytes in %llu ns\n",MATRIX_BYTES,(unsigned long long)ns);
    weights_base=packed;
    window32(input,sizeof input);
    window32(output.logits,sizeof output.logits);
}
#else
static void map_matrix(Transformer *t) {
    REQUIRE(t->weights.wcls==t->data+7);
    REQUIRE(t->file_size>=MATRIX_BYTES+128);
    window32(t->data,MATRIX_BYTES+128);
    weights_base=t->data;
    window32(input,sizeof input);
    window32(output.logits,sizeof output.logits);
}
#endif
static Startup open_stream(Worker *workers,int n,int rep,int mode) {
#if SPU_PHASE == 5
    REQUIRE(!mode);
    Startup s=start_program(workers,n,rep,direct_image,sizeof direct_image);
#else
    const unsigned char *code=mapped_image;
    size_t bytes=sizeof mapped_image;
#if SPU_PHASE == 7
    _Static_assert(sizeof(reuse_image)==sizeof(mapped_image),"reuse image ABI");
    if (mode) code=reuse_image;
#elif SPU_PHASE == 8
    _Static_assert(sizeof(pipeline_image)==496,"pipeline image ABI");
#ifdef SPU_SCHEDULE
    _Static_assert(sizeof(quick_image)==sizeof(pipeline_image),"startup ABI");
    REQUIRE(mode==2 || mode==3);
    if (mode==3) {
        code=quick_image;
        bytes=sizeof quick_image;
    }
#else
    REQUIRE(mode==0 || mode==2);
#endif
    if (mode==2) {
        code=pipeline_image;
        bytes=sizeof pipeline_image;
    }
#else
    REQUIRE(!mode);
#endif
    Startup s=start_program(workers,n,rep,code,bytes);
#endif
    REQUIRE(__builtin_popcount(s.mask)==n);
    memset(&output,0xa5,sizeof output);
    for (int i=0;i<n;i++) {
        send_word(workers+i,1);
        send_address(workers+i,input);
        send_address(workers+i,output.logits);
        send_address(workers+i,weights_base);
    }
    return s;
}

static int project_stream(Worker *workers,int n,const float *x,float *dst) {
    memcpy(input,x,sizeof input);
    __sync_synchronize();
    int dispatched=0;
    for (int base=0;base<TILES_TOTAL;base+=n*STREAM_WIDTH) {
        int active=0;
        for (int i=0;i<n;i++) {
            int offset=base+i*STREAM_WIDTH;
            if (offset>=TILES_TOTAL) break;
            int len=TILES_TOTAL-offset;
            if (len>STREAM_WIDTH) len=STREAM_WIDTH;
            REQUIRE(offset>=0 && offset<32768 && len>0 && len<=255 && offset+len<=TILES_TOTAL);
            send_word(workers+i,((unsigned)offset<<8)|len);
            active++;
        }
        for (int i=0;i<active;i++) expect(workers+i,1);
        dispatched+=active;
    }
    __sync_synchronize();
    for (int i=0;i<VOCAB;i++) dst[i]=output.logits[i][0];
    REQUIRE(dispatched==(TILES_TOTAL+STREAM_WIDTH-1)/STREAM_WIDTH);
    return dispatched;
}

#ifdef SPU_SCHEDULE
#include "schedule.h"
#endif

static void check_stream(void) {
    for (int k=0;k<32;k++)
        REQUIRE(output.first[k]==0xa5a5a5a5u && output.last[k]==0xa5a5a5a5u);
}

#ifndef SPU_GENERATION
static uint64_t direct(int n,int rep,const float *x,int *commands,int mode) {
    Worker workers[MAX_SPU];
    open_stream(workers,n,rep,mode);
    uint64_t start=now();
    *commands=project_stream(workers,n,x,result);
    uint64_t elapsed=now()-start;
    check_stream();
    for (int i=0;i<VOCAB;i++) for (int k=1;k<4;k++)
        REQUIRE(output.logits[i][k]==result[i]);
    stop_workers(workers,n);
    return elapsed;
}
#endif
