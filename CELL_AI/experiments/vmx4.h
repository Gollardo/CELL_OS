/* A02-05. Transpose the four product vectors in registers so every lane
 * sums one output in increasing column order. No repacking or padding. */
#include <altivec.h>
#include <stdint.h>
#undef vector
#undef bool
#undef pixel
#define matmul scalar_tail
#include "rows4.h"
#undef matmul

typedef __vector float Float4;
#ifdef TEST_VMX
static unsigned long vmx_blocks;
#endif

void rows4_kernel(float *out, float *x, float *w, int n, int d) {
    /* x is calloc-aligned in the model. Odd widths break the common row
     * alignment; take the proven scalar path for those calls. */
    if (n<8 || n%4 || ((uintptr_t)x & 15u)) {
        scalar_tail(out,x,w,n,d);
        return;
    }
    const int head=(int)((-(uintptr_t)w & 15u)/sizeof(float));
    const int end=head+((n-head)/4)*4;
    const Float4 nz=vec_splats(-0.0f);
    const __vector unsigned char shift=vec_lvsl(0,x+head);
    int i=0;
    for (;i<=d-4;i+=4) {
        const float *a=w+(size_t)i*n, *b=a+n, *c=b+n, *e=c+n;
#ifdef CELL_PREFETCH
        /* A02-06. Read hints for the next whole group in this worker's
         * partition. All addresses are inside the original matrix. */
        if (i<=d-8) {
            const float *next=w+(size_t)(i+4)*n;
            for (size_t j=0;j<(size_t)n*4;j+=32)
                __builtin_prefetch(next+j,0,1);
        }
#endif
        float sa=0, sb=0, sc=0, se=0;
        for (int j=0;j<head;j++) {
            sa+=x[j]*a[j]; sb+=x[j]*b[j]; sc+=x[j]*c[j]; se+=x[j]*e[j];
        }
        Float4 sum={sa,sb,sc,se};
        for (int j=head;j<end;j+=4) {
            /* vec_ld rounds down. The pair spans x[j]..x[j+3] and stays
             * inside x because the base is aligned and n is divisible by 4. */
            Float4 v=vec_ld(0,x+j);
            if (head) v=vec_perm(v,vec_ld(12,x+j),shift);
            Float4 p=vec_madd(vec_ld(0,a+j),v,nz);
            Float4 q=vec_madd(vec_ld(0,b+j),v,nz);
            Float4 r=vec_madd(vec_ld(0,c+j),v,nz);
            Float4 s=vec_madd(vec_ld(0,e+j),v,nz);
            Float4 ac0=vec_mergeh(p,r), ac1=vec_mergel(p,r);
            Float4 be0=vec_mergeh(q,s), be1=vec_mergel(q,s);
            sum=vec_add(sum,vec_mergeh(ac0,be0));
            sum=vec_add(sum,vec_mergel(ac0,be0));
            sum=vec_add(sum,vec_mergeh(ac1,be1));
            sum=vec_add(sum,vec_mergel(ac1,be1));
#ifdef TEST_VMX
            vmx_blocks++;
#endif
        }
        sa=sum[0]; sb=sum[1]; sc=sum[2]; se=sum[3];
        for (int j=end;j<n;j++) {
            sa+=x[j]*a[j]; sb+=x[j]*b[j]; sc+=x[j]*c[j]; se+=x[j]*e[j];
        }
        out[i]=sa; out[i+1]=sb; out[i+2]=sc; out[i+3]=se;
    }
    if (i<d) scalar_tail(out+i,x,w+(size_t)i*n,n,d-i);
}
