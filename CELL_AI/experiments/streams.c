/* A01-04. Fixed total bytes per pass and four vector accumulators.
 * Change the traversal order between contiguous and four parallel rows. */
#define _GNU_SOURCE
#include <altivec.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <stdint.h>
typedef __vector unsigned int vu;
enum { ROW=288, ROWS=32000, N=ROW*ROWS, PASSES=3 };
static double stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) abort();
    return t.tv_sec+1e-9*t.tv_nsec;
}
__attribute__((noinline,noclone))
static uint32_t read_order(const unsigned *p, int stride) {
    vu a=vec_splats(0u), b=a, c=a, d=a;
    for (int pass=0; pass<PASSES; ++pass) {
        __asm__ volatile("" ::: "memory");
        for (int block=0; block<N; block+=4*ROW) {
            const unsigned *q=p+block;
            int increment=stride==ROW ? 4 : 16;
            for (int j=0; j<ROW/4; ++j) {
                const unsigned *r=q+j*increment;
                a=vec_xor(a,vec_ld(0,r));
                b=vec_xor(b,vec_ld(0,r+stride));
                c=vec_xor(c,vec_ld(0,r+2*stride));
                d=vec_xor(d,vec_ld(0,r+3*stride));
            }
        }
    }
    a=vec_xor(vec_xor(a,b),vec_xor(c,d));
    return a[0]^a[1]^a[2]^a[3];
}
int main(void) {
    unsigned *p;
    if (posix_memalign((void **)&p,128,N*sizeof(*p))) return 1;
    unsigned expected=0, seed=42;
    for (int i=0;i<N;i++) {
        seed^=seed<<13; seed^=seed>>17; seed^=seed<<5;
        p[i]=seed;
        expected^=seed;
    }
    for (int round=0;round<=6;round++) {
        for (int i=0;i<2;++i) {
            int rows=(i+round)%2 ? 4 : 1;
            double begin=stamp();
            unsigned got=read_order(p,rows==4 ? ROW : 4);
            double duration=stamp()-begin;
            if (got!=expected || duration<=0) return 2;
            if (round) printf("{\"round\":%d,\"streams\":%d,\"seconds\":%.9f,"
                "\"bytes\":%d,\"gbs\":%.7f,\"xor\":%u}\n",
                round,rows,duration,4*N*PASSES,4.0*N*PASSES/duration/1e9,got);
        }
    }
    free(p);
}
