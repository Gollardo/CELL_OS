/* A03-04: same two transfers and reduction per eight consecutive rows as A03-03.
 * Keep x before every tile so only the number of handshakes changes on SPU.
 * Each worker starts afresh at slot 0 for each command. */
enum { MAX_TILES=64, TILES_TOTAL=VOCAB/ROWS };
_Static_assert(sizeof(Block)==10752 && sizeof(tiles_image)==292,"worker stride and code");
static Block queue[MAX_SPU][MAX_TILES] __attribute__((aligned(128)));

#define CELL_WINDOW32
static void window32(const void *p,size_t bytes) {
    uintptr_t base=(uintptr_t)p;
    REQUIRE(!(base&127) && bytes && bytes-1<=UINT32_MAX-(uint32_t)base);
}
static uint64_t tiled(int n,int rep,int width,float *x,float *w,int *commands) {
    Worker workers[MAX_SPU];
    REQUIRE(width>=1 && width<=MAX_TILES);
    Startup s=start_program(workers,n,rep,tiles_image,sizeof tiles_image);
    REQUIRE(__builtin_popcount(s.mask)==n);
    for (int i=0;i<n;i++) {
        Block *b=queue[i];
        window32(b,width*sizeof *b);
        for (int j=0;j<width;j++) {
            memset(b[j].guard1,0xa5,sizeof b[j].guard1);
            memset(b[j].guard2,0xa5,sizeof b[j].guard2);
            memset(b[j].y,0xff,sizeof b[j].y);
        }
        send_word(workers+i,1);
        send_address(workers+i,b);
        send_address(workers+i,b->y);
    }
    uint64_t t=now();
    for (int i=0;i<n;i++) for (int j=0;j<width;j++)
        memcpy(queue[i][j].x,x,sizeof queue[i][j].x);
    int dispatched=0;
    for (int base=0;base<TILES_TOTAL;base+=width*n) {
        int count[MAX_SPU]={0};
        for (int i=0;i<n;i++) {
            int offset=base+i*width;
            if (offset>=TILES_TOTAL) break;
            int len=TILES_TOTAL-offset;
            if (len>width) len=width;
            count[i]=len;
            for (int j=0;j<len;j++)
                memcpy(queue[i][j].w,w+(offset+j)*ROWS*WIDTH,sizeof queue[i][j].w);
            __sync_synchronize();
            send_word(workers+i,len);
            dispatched++;
        }
        for (int i=0;i<n && count[i];i++) {
            expect(workers+i,1);
            __sync_synchronize();
            for (int j=0;j<count[i];j++) for (int k=0;k<ROWS;k++)
                result[(base+i*width+j)*ROWS+k]=queue[i][j].y[k][0];
        }
    }
    uint64_t elapsed=now()-t;
    REQUIRE(dispatched==(TILES_TOTAL+width-1)/width);
    *commands=dispatched;
    for (int i=0;i<n;i++) for (int j=0;j<width;j++) for (int k=0;k<32;k++)
        REQUIRE(queue[i][j].guard1[k]==0xa5a5a5a5u && queue[i][j].guard2[k]==0xa5a5a5a5u);
    stop_workers(workers,n);
    return elapsed;
}
