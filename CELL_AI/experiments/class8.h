/* A02-11. Only the classifier enters this kernel. Two groups share x
 * and keep the original left-to-right accumulation in every lane. */
#ifdef __ALTIVEC__
typedef struct { Float4 a,b,c,d; } Columns4;
static inline Columns4 products4(const float *w, size_t n, Float4 x) {
    Float4 nz=vec_splats(-0.0f);
    Float4 p=vec_madd(vec_ld(0,w),x,nz);
    Float4 q=vec_madd(vec_ld(0,w+n),x,nz);
    Float4 r=vec_madd(vec_ld(0,w+2*n),x,nz);
    Float4 s=vec_madd(vec_ld(0,w+3*n),x,nz);
    Float4 ac0=vec_mergeh(p,r), ac1=vec_mergel(p,r);
    Float4 bd0=vec_mergeh(q,s), bd1=vec_mergel(q,s);
    return (Columns4){vec_mergeh(ac0,bd0),vec_mergel(ac0,bd0),
                      vec_mergeh(ac1,bd1),vec_mergel(ac1,bd1)};
}
#ifdef TEST_CLASS8
static unsigned long class_blocks;
#endif
#endif

static void rows8_kernel(float *out,float *x,float *w,int n,int d) {
#ifdef __ALTIVEC__
    if (n>=8 && n%4==0 && !((uintptr_t)x&15u)) {
        const int head=(int)((-(uintptr_t)w&15u)/sizeof(float));
        const int end=head+((n-head)/4)*4;
        const __vector unsigned char shift=vec_lvsl(0,x+head);
        int i=0;
        for (;i<=d-8;i+=8) {
            const float *base=w+(size_t)i*n;
            float edges[8] __attribute__((aligned(16)))={0};
            for (int j=0;j<head;j++)
                for (int k=0;k<8;k++) edges[k]+=x[j]*base[(size_t)k*n+j];
            Float4 lo=vec_ld(0,edges),hi=vec_ld(16,edges);
            for (int j=head;j<end;j+=4) {
                Float4 v=vec_ld(0,x+j);
                if (head) v=vec_perm(v,vec_ld(12,x+j),shift);
                Columns4 a=products4(base+j,n,v);
                Columns4 b=products4(base+j+(size_t)4*n,n,v);
                lo=vec_add(lo,a.a); hi=vec_add(hi,b.a);
                lo=vec_add(lo,a.b); hi=vec_add(hi,b.b);
                lo=vec_add(lo,a.c); hi=vec_add(hi,b.c);
                lo=vec_add(lo,a.d); hi=vec_add(hi,b.d);
#ifdef TEST_CLASS8
                __atomic_fetch_add(&class_blocks,1,__ATOMIC_RELAXED);
#endif
            }
            vec_st(lo,0,edges);
            vec_st(hi,16,edges);
            for (int j=end;j<n;j++)
                for (int k=0;k<8;k++) edges[k]+=x[j]*base[(size_t)k*n+j];
            memcpy(out+i,edges,sizeof edges);
        }
        if (i<d) rows4_kernel(out+i,x,w+(size_t)i*n,n,d-i);
        return;
    }
#endif
    rows4_kernel(out,x,w,n,d);
}
