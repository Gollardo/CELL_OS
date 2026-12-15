/* Coding of a group of 64: biased bytes, or two columns of 32 nibbles.
 * All group scales follow the codes (two big-endian bytes per group). */
static float scale_value(const unsigned char *p) {
    uint32_t bits=((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16);
    float v;
    memcpy(&v,&bits,4);
#ifdef CELL_UPLINK
    CHECK(v!=0 && isfinite(v));
#else
    CHECK(v>0 && isfinite(v));
#endif
    return v;
}

#ifdef UNPACK_VMX
typedef __vector unsigned char VBytes;
/* Put each byte in the low eight bits of the mantissa of 2^23.
 * Subtracting the same 2^23 plus the bias gives exact signed integers. */
static inline void vector16(VBytes q,float *dst,Float4 scale,Float4 bias) {
    const VBytes a={0,1,2,16,0,1,2,17,0,1,2,18,0,1,2,19};
    const VBytes b={0,1,2,20,0,1,2,21,0,1,2,22,0,1,2,23};
    const VBytes c={0,1,2,24,0,1,2,25,0,1,2,26,0,1,2,27};
    const VBytes d={0,1,2,28,0,1,2,29,0,1,2,30,0,1,2,31};
    VBytes base=(VBytes)vec_splats(8388608.0f);
    Float4 nz=vec_splats(-0.0f);
#define GROUP(mask,off) vec_st(vec_madd(vec_sub((Float4)vec_perm(base,q,mask),bias),scale,nz),off,dst)
    GROUP(a,0);
    GROUP(b,16);
    GROUP(c,32);
    GROUP(d,48);
#undef GROUP
}
#endif

static void unpack_part(unsigned char *src,int count,int bits) {
    CHECK(count>0 && count<=MAXW && !((uintptr_t)src&15));
    if (bits==16) {
#ifdef UNPACK_VMX
        CHECK(count%8==0);
        expand_bf16(src,weights,count);
#else
        for (int i=0;i<count;i++) {
            uint32_t b=((uint32_t)src[2*i+1]<<24)|((uint32_t)src[2*i]<<16);
            memcpy(weights+i,&b,4);
        }
#endif
        return;
    }
    CHECK((bits==4 || bits==8) && !(count%64));
    const unsigned char *sc=src+count*bits/8;
    for (int i=0;i<count;i+=64) {
        float s=scale_value(sc+i/32);
        const unsigned char *block=src+i*bits/8;
#ifdef UNPACK_VMX
        Float4 unit=vec_splats(s);
        if (bits==4) {
            Float4 offset=vec_splats(8388616.0f);
            VBytes a=vec_ld(0,block),b=vec_ld(16,block);
            VBytes mask=vec_splats((unsigned char)15),shift=vec_splats((unsigned char)4);
            vector16(vec_and(a,mask),weights+i,unit,offset);
            vector16(vec_and(b,mask),weights+i+16,unit,offset);
            vector16(vec_sr(a,shift),weights+i+32,unit,offset);
            vector16(vec_sr(b,shift),weights+i+48,unit,offset);
        } else {
            for (int j=0;j<64;j+=16)
                vector16(vec_ld(j,block),weights+i+j,unit,vec_splats(8388736.0f));
        }
#else
        for (int j=0;j<64;j++) {
            int v=bits==8?block[j]-128:((block[j%32]>>(4*(j/32)))&15)-8;
            weights[i+j]=s*v;
        }
#endif
    }
}
