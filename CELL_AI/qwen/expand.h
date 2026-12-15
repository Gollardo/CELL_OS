#if !defined(__ALTIVEC__) || __BYTE_ORDER__ != __ORDER_BIG_ENDIAN__
#error "This BF16 path requires big-endian PPE AltiVec"
#endif
#include <altivec.h>
static void expand_bf16(const unsigned char *packed,float *weights,int count) {
    /* Eight little-endian BF16 values become two big-endian FP32 vectors.
     * Each output halfword below the BF16 bits must be zero, even for -0. */

    typedef __vector unsigned char Bytes16;
    const Bytes16 a={1,0,16,16,3,2,16,16,5,4,16,16,7,6,16,16};
    const Bytes16 b={9,8,16,16,11,10,16,16,13,12,16,16,15,14,16,16};
    const Bytes16 zero=vec_splats((unsigned char)0);
    for (int i=0;i<count;i+=8) {
        Bytes16 raw=vec_ld(0,packed+2*i);
        vec_st((__vector float)vec_perm(raw,zero,a),0,weights+i);
        vec_st((__vector float)vec_perm(raw,zero,b),16,weights+i);
    }
}
