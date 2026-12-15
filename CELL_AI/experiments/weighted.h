/* A02-09. Each lane accumulates a different channel in time order.
 * Output, weights and value cache are disjoint arrays in forward(). */
#include <stdint.h>
#ifdef __ALTIVEC__
#include <altivec.h>
#undef vector
#undef bool
#undef pixel
#ifdef TEST_VALUES
static unsigned long value_blocks;
#endif
#endif

static void weighted_values(float *out, const float *att, const float *values,
                            int len, int width, int stride) {
    int col=0;
#ifdef __ALTIVEC__
    /* Keep a block of 12 independent vectors across the history scan. */
    if (!(((uintptr_t)values|(uintptr_t)out)&15u) && stride%4==0) {
        enum { VECS=12, BLOCK=4*VECS };
        const __vector float nz=vec_splats(-0.0f);
        for (;col<=width-BLOCK;col+=BLOCK) {
            __vector float acc[VECS]={0};
            for (int t=0;t<len;t++) {
                const float *row=values+(size_t)t*stride+col;
                __vector float weight=vec_splats(att[t]);
                #pragma GCC unroll 12
                for (int j=0;j<VECS;j++) {
                    __vector float prod=vec_madd(weight,vec_ld(16*j,row),nz);
                    acc[j]=vec_add(acc[j],prod);
                }
            }
            #pragma GCC unroll 12
            for (int j=0;j<VECS;j++) vec_st(acc[j],16*j,out+col);
#ifdef TEST_VALUES
            value_blocks++;
#endif
        }
    }
#endif
    if (col==width) return;
    memset(out+col,0,(width-col)*sizeof(float));
    for (int t=0;t<len;t++) {
        const float *row=values+(size_t)t*stride;
        for (int i=col;i<width;i++) out[i]+=att[t]*row[i];
    }
}
