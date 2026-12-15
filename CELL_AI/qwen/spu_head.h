/* Same quick-start handshake and persistent workers as A05-12.
 * Within each chunk all six workers finish one contiguous range. */
#define SPU_SCHEDULE 0
#include "spu/engine.h"

static Worker pool[MAX_SPU];
static float input_head[D] ALIGNED;
static struct {
    uint32_t first[32];
    float logits[CHUNK][4];
    uint32_t last[32];
} output_head ALIGNED;

_Static_assert(D==896 && CHUNK%4==0 && MAXW>=D*CHUNK, "Qwen tile");
#ifdef CELL_PACKED
_Static_assert(sizeof quick_image==2000,"SPU INT4 program");
#elif defined(CELL_QUAD)
_Static_assert(sizeof quick_image==1696,"SPU quad program");
#else
_Static_assert(sizeof quick_image==456,"SPU classifier text");
#endif

static void dma_range(void *ptr,size_t bytes) {
    uintptr_t addr=(uintptr_t)ptr;
    CHECK(!(addr&127) && bytes && (uint64_t)(uint32_t)addr+bytes<=UINT64_C(0x100000000));
}

#ifdef CELL_QUAD
#include "stream/quad.h"
#endif

static void begin_spu(void) {
#ifdef CELL_QUAD
    quad_init();
#endif
    dma_range(input_head,sizeof input_head);
    dma_range(weights,CHUNK*D*sizeof(float));
    dma_range(output_head.logits,sizeof output_head.logits);
    for (int i=0;i<32;i++) {
        output_head.first[i]=0x1234fedc;
        output_head.last[i]=0xabcd9876;
    }
    Startup s=start_program(pool,MAX_SPU,0,quick_image,sizeof quick_image);
    CHECK(s.mask==63);
    for (int i=0;i<MAX_SPU;i++) {
        send_word(pool+i,1);
        send_address(pool+i,input_head);
        send_address(pool+i,output_head.logits);
        send_address(pool+i,weights);
#ifdef CELL_QUAD
        send_address(pool+i,body_x);
        send_address(pool+i,body_out.y);
#ifdef CELL_PACKED
        send_address(pool+i,packed);
#endif
#endif
    }
}

static void classify(float *dst,float *activation,int count) {
#if defined(CELL_PACKED) && CELL_PACKED == 2
    CHECK(count==CHUNK || count==V%CHUNK || count==K);
    quad_matmul(dst,activation,D,count,1);
    return;
#endif
    CHECK(count>0 && count<=CHUNK && count%4==0);
    memcpy(input_head,activation,sizeof input_head);
    memset(output_head.logits,0xff,sizeof output_head.logits);
    __sync_synchronize();
    int tiles=count/4;
    for (int i=0;i<MAX_SPU;i++) {
        int start=i*tiles/MAX_SPU,len=(i+1)*tiles/MAX_SPU-start;
        CHECK(len>=1 && len<=255 && start+len<=tiles);
        send_word(pool+i,(start<<8)|len);
    }
    for (int i=0;i<MAX_SPU;i++) expect(pool+i,1);
    __sync_synchronize();
    for (int i=0;i<count;i++) {
        float *a=output_head.logits[i];
        CHECK(isfinite(a[0]) && a[0]==a[1] && a[0]==a[2] && a[0]==a[3]);
        dst[i]=a[0];
    }
    for (int i=count;i<CHUNK;i++) for (int j=0;j<4;j++) CHECK(isnan(output_head.logits[i][j]));
    for (int i=0;i<32;i++)
        CHECK(output_head.first[i]==0x1234fedc && output_head.last[i]==0xabcd9876);
}
