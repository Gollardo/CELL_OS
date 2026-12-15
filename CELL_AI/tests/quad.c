/* Run only in CELL_AI tmpfs on PS3. Never open a weight file.
 * Small integer products are exactly representable in both accumulation
 * orders. A second pass covers non-integer inputs and estimates drift. */
#define main qwen_stream_main
#include "qwen/main.c"
#undef main

static float actual[PROMPT*H+64] ALIGNED,expected[PROMPT*H+64] ALIGNED;
static uint32_t seed=801119;
static float value(int exact) {
    seed=1664525u*seed+1013904223u;
    return exact?(float)((int)(seed>>28)-8):(int32_t)seed*0x1p-32f;
}

#ifdef CELL_PACKED
/* Build codes independently, compare the PPE reference to the SPU unpacker. */
static void quantize_test(int size,int exact) {
    CHECK(size>0 && size<=MAXW && !(size%64));
    memset(packed,0,size/2);
    for (int i=0;i<size;i+=64) {
        uint32_t bits=exact?0x3f800000u:0x3c000000u|((unsigned)(i/64%128)<<16);
        if (i%128) bits|=0x80000000u;
        float scale;
        memcpy(&scale,&bits,4);
        packed[size/2+i/32]=(unsigned char)(bits>>24);
        packed[size/2+i/32+1]=(unsigned char)(bits>>16);
        for (int j=0;j<64;j++) {
            int v=(int)value(1);
            packed[i/2+j%32]|=(unsigned char)((v+8)<<(4*(j/32)));
            weights[i+j]=scale*v;
        }
    }
}
#endif

static void trial(int n,int d,int m,int exact) {
    require_guard();
#ifdef CELL_PACKED
    quantize_test(n*d,exact);
#else
    for (int i=0;i<n*d;i++) weights[i]=value(exact);
#endif
    for (int i=0;i<n*m;i++) ((float *)up)[i]=value(exact);
    memset(actual,0x55,sizeof actual);
    memset(expected,0x55,sizeof expected);
    double t=tick();
    for (int i=0;i<m;i++) matmul(expected+32+i*d,(float *)up+i*n,weights,n,d);
    double ppe=tick()-t;
    t=tick();
    quad_matmul(actual+32,(float *)up,n,d,m);
    double spu=tick()-t,peak=0,err=0,norm=0;
    for (int i=0;i<32+m*d+32;i++) {
        float a=actual[i],b=expected[i];
        if (i<32 || i>=32+m*d || exact) CHECK(a==b);
        if (i>=32 && i<32+m*d) {
            double diff=(double)a-b;
            if (peak<fabs(diff)) peak=fabs(diff);
            err+=diff*diff;
            norm+=(double)b*b;
        }
    }
    CHECK(norm>0 && isfinite(err) && peak<=.01 && err<=1e-6*norm);
    printf("{\"event\":\"matrix\",\"n\":%d,\"d\":%d,\"m\":%d,\"exact\":%d,"
           "\"peak\":%.9g,\"rel\":%.9g,\"ppe_s\":%.9g,\"spu_s\":%.9g}\n",
           n,d,m,exact,peak,sqrt(err/norm),ppe,spu);
    require_guard();
}

static void test_head(int count) {
#if defined(CELL_PACKED) && CELL_PACKED==2
    quantize_test(D*count,1);
#else
    for (int i=0;i<D*count;i++) weights[i]=value(1);
#endif
    for (int i=0;i<D;i++) x[0][i]=value(1);
    matmul(expected,x[0],weights,D,count);
    classify(actual,x[0],count);
    for (int i=0;i<count;i++) CHECK(actual[i]==expected[i]);
    require_guard();
}

int main(void) {
    deadline=tick()+35;
    read_limit=8*MIB;
    write_limit=8*MIB;
    initial=sample();
    min_avail=initial.avail;
    CHECK(min_avail>=125000 && initial.zram==0 && initial.vram<24576);
    require_guard();
    begin_spu();
    test_head(128);
    for (int exact=1;exact>=0;exact--) {
        trial(D,K,1,exact);
        trial(D,K,2,exact);
        trial(D,D,3,exact);
        trial(D,H,4,exact);
        trial(H,D,5,exact);
        trial(D,H,7,exact);
        trial(D,K,PROMPT,exact);
        test_head(CHUNK);
        test_head(V%CHUNK);
    }
    stop_workers(pool,MAX_SPU);
    require_guard();
    stats("end","ok");
    return 0;
}
