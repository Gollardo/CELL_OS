/* Four positions share a weight tile on each of the six SPUs. All DMA
 * bases are fixed before publishing work. Only body_out.y receives PUTs. */
static float body_x[4*H] ALIGNED;
static struct {
    uint32_t first[32];
    float y[H][4];
    uint32_t last[32];
} body_out ALIGNED;

_Static_assert(D==896 && K==128 && H==4864 && H*D==MAXW,"quad dimensions");
_Static_assert(4*H*sizeof(float)==77824 && 4*D*sizeof(float)==14336,"quad extents");
_Static_assert(sizeof body_out.y==77824 && (H/4+5)/6<=255,"quad output");

static void quad_init(void) {
    dma_range(body_x,sizeof body_x);
    dma_range(body_out.y,sizeof body_out.y);
    dma_range(weights,sizeof weights);
#ifdef CELL_PACKED
    dma_range(packed,MAXW/64*34);
#endif
    for (int j=0;j<32;j++) {
        body_out.first[j]=0x57f32ac1;
        body_out.last[j]=0x81dca652;
    }
}

static uint32_t quad_job(int n,int d,int i) {
    int head=0;
#if defined(CELL_PACKED) && CELL_PACKED == 2
    head=(d==CHUNK || d==V%CHUNK);
#endif
    CHECK((n==D && (d==K || d==D || d==H || head)) || (n==H && d==D));
    CHECK(i>=0 && i<MAX_SPU && d%4==0);
    int tiles=d/4,start=tiles*i/MAX_SPU,end=tiles*(i+1)/MAX_SPU;
    CHECK(start>=0 && start<end && end<=tiles && end-start<=255);
    CHECK((uint64_t)end*4*n<=MAXW && 4*end<=H && start<=65535);
    return ((n==D?1u:2u)<<24)|((unsigned)start<<8)|(unsigned)(end-start);
}

static void quad_matmul(float *dst,const float *src,int n,int d,int count) {
    uint32_t commands[MAX_SPU];
#ifdef CELL_MULTI
    CHECK(count>=1 && count<=ROW_CAP);
#else
    CHECK(count>=1 && count<=PROMPT);
#endif
    for (int i=0;i<MAX_SPU;i++) commands[i]=quad_job(n,d,i);
    for (int p=0;p<count;p+=4) {
        int valid=count-p>4?4:count-p;
        memcpy(body_x,src+(size_t)p*n,(size_t)valid*n*sizeof(float));
        if (valid<4) memset(body_x+valid*n,0,(size_t)(4-valid)*n*sizeof(float));
        memset(body_out.y,0xff,sizeof body_out.y);
        __sync_synchronize();
        for (int i=0;i<MAX_SPU;i++) {
            send_word(pool+i,commands[i]);
#ifdef CELL_PACKED
            /* The scale plane begins directly after the 4-bit codes. */
            send_word(pool+i,(uint32_t)(n*d/2));
#endif
        }
        for (int i=0;i<MAX_SPU;i++) expect(pool+i,1);
        __sync_synchronize();
        for (int i=0;i<d;i++) for (int t=0;t<4;t++) {
            float y=body_out.y[i][t];
            CHECK(isfinite(y));
            if (t<valid) dst[(size_t)(p+t)*d+i]=y;
            else CHECK(y==0);
        }
        for (int i=d;i<H;i++) for (int t=0;t<4;t++) CHECK(isnan(body_out.y[i][t]));
        for (int i=0;i<32;i++)
            CHECK(body_out.first[i]==0x57f32ac1 && body_out.last[i]==0x81dca652);
    }
}
