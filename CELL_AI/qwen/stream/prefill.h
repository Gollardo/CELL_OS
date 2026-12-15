/* Q07-06. Modes 1 and 2 are the single-thread scalar control and the
 * unchanged rows4 algorithm with one SMT rendezvous per matrix. Mode 3
 * keeps four rows and eight positions in registers, in column order. Mode 4 also keeps the four
 * input vectors whole before broadcasting their lanes. */
#if CELL_BATCH < 1 || CELL_BATCH > 4
#error Unsupported CELL_BATCH
#endif

#if CELL_BATCH >= 3
enum { TILE=8 };
_Static_assert(PROMPT%TILE==0 && H>=D, "prefill size");
static Float4 packed_x[PROMPT*H/4] ALIGNED;

static inline void transpose4(Float4 a,Float4 b,Float4 c,Float4 d,
                              Float4 *u,Float4 *v,Float4 *w,Float4 *t) {
    Float4 ac=vec_mergeh(a,c),bd=vec_mergeh(b,d);
    *u=vec_mergeh(ac,bd);
    *v=vec_mergel(ac,bd);
    ac=vec_mergel(a,c);
    bd=vec_mergel(b,d);
    *w=vec_mergeh(ac,bd);
    *t=vec_mergel(ac,bd);
}

static void pack_positions(const float *x,int n,int count) {
    const Float4 zero=vec_splats(0.0f);
    for (int p=0;p<count;p+=TILE) {
        for (int k=0;k<TILE;k+=4) {
            Float4 *dst=packed_x+(size_t)p*n/4+k/4;
            for (int j=0;j<n;j+=4) {
#define GET(i) (p+k+(i)<count?vec_ld(0,x+(size_t)(p+k+(i))*n+j):zero)
                transpose4(GET(0),GET(1),GET(2),GET(3),dst,dst+2,dst+4,dst+6);
#undef GET
                dst+=8;
            }
        }
    }
}

static inline void store_positions(float *out,int stride,int rem,
                                   Float4 a,Float4 b,Float4 c,Float4 d) {
    Float4 u,v,w,t;
    transpose4(a,b,c,d,&u,&v,&w,&t);
    vec_st(u,0,out);
    if (rem>=2) vec_st(v,0,out+stride);
    if (rem>=3) vec_st(w,0,out+2*stride);
    if (rem>=4) vec_st(t,0,out+3*stride);
}

static void tile8(float *restrict out,const Float4 *restrict x,
                  const float *restrict w,int n,int rows,int stride,int count) {
    const Float4 zero=vec_splats(0.0f),nz=vec_splats(-0.0f);
    for (int p=0;p<count;p+=TILE) {
        for (int r=0;r<rows;r+=4) {
            const float *a=w+(size_t)r*n,*b=a+n,*c=b+n,*d=c+n;
            Float4 a0=zero,b0=zero,c0=zero,d0=zero,a1=zero,b1=zero,c1=zero,d1=zero;
            const Float4 *src=x+(size_t)p*n/4;
            for (int j=0;j<n;j+=4) {
                Float4 wa=vec_ld(0,a+j),wb=vec_ld(0,b+j),wc=vec_ld(0,c+j),wd=vec_ld(0,d+j);
                /* Round the product before addition, exactly like vmx4.h.
                 * Each x vector holds one column of four positions. */
#if CELL_BATCH == 4
/* GCC 14 scalarizes vec_splat here into lwz, stw and lvewx. Keep
 * both operands of the lane broadcast in vector registers. */
#define BROADCAST(dst,src,idx) __asm__("vspltw %0,%1,%2" : "=v"(dst) : "v"(src),"i"(idx))
#else
#define BROADCAST(dst,src,idx) dst=vec_splat(src,idx)
#endif
#define ROW(v,lane) do { \
    Float4 coeff; \
    BROADCAST(coeff,w##v,lane); \
    v##0=vec_add(v##0,vec_madd(coeff,src[2*(lane)],nz)); \
    v##1=vec_add(v##1,vec_madd(coeff,src[2*(lane)+1],nz)); \
} while(0)
#define COLUMN(i) do { ROW(a,i); ROW(b,i); ROW(c,i); ROW(d,i); } while(0)
                COLUMN(0); COLUMN(1);
#if CELL_BATCH == 4
                /* Bound the lifetime of intermediates on the 32-vector PPE.
                 * No code, no memory fence, no change of the sums. */
                __asm__("" : "+v"(a0),"+v"(b0),"+v"(c0),"+v"(d0),
                             "+v"(a1),"+v"(b1),"+v"(c1),"+v"(d1),
                             "+v"(wa),"+v"(wb),"+v"(wc),"+v"(wd));
#endif
                COLUMN(2); COLUMN(3);
#undef COLUMN
#undef ROW
#undef BROADCAST
                src+=8;
            }
            float *dst=out+(size_t)p*stride+r;
            store_positions(dst,stride,count-p,a0,b0,c0,d0);
            if (count-p>4) store_positions(dst+4*stride,stride,count-p-4,a1,b1,c1,d1);
        }
    }
}
#endif

static void batch_rows(float *out,float *x,float *w,int n,int rows,int stride,int count) {
#if CELL_BATCH >= 3
    (void)x;
    tile8(out,packed_x,w,n,rows,stride,count);
#else
    for (int p=0;p<count;p++) rows4_kernel(out+p*stride,x+p*n,w,n,rows);
#endif
}

static void prefill_matmul(float *out,float *x,float *w,int n,int d,int count) {
    CHECK(count>=2 && count<=PROMPT && n>0 && n<=H && !(n%4) && d>=8 && !(d%8));
    CHECK(!(((uintptr_t)x|(uintptr_t)w|(uintptr_t)out)&15u));
#if CELL_BATCH == 1
    for (int p=0;p<count;p++) for (int i=0;i<d;i++) {
        float sum=0;
        for (int j=0;j<n;j++) sum+=w[(size_t)i*n+j]*x[p*n+j];
        out[p*d+i]=sum;
    }
#else
#if CELL_BATCH >= 3
    pack_positions(x,n,count);
#endif
    team.positions=count;
    team.stride=d;
    matmul(out,x,w,n,d);
    team.positions=0;
#endif
}
