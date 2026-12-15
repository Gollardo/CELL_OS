/* Run the exact ppc64 big-endian kernels in QEMU before using the PS3. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(v) do { if (!(v)) {fprintf(stderr,"failed at %d: %s\n",__LINE__,#v); exit(2);} } while (0)
#define ALIGNED __attribute__((aligned(128)))
enum { D=896, H=4864, PROMPT=64, ROWS=128 };
#define CELL_VMX
#define CELL_CLASS8
#include "smt.h"
#include "qwen/stream/prefill.h"
static float act[PROMPT*H] ALIGNED,mat[ROWS*H] ALIGNED;
static float got[PROMPT*ROWS+32] ALIGNED,want[PROMPT*ROWS+32] ALIGNED;
static float value(void) {
    static uint32_t v=1477;
    v=v*1664525u+1013904223u;
    return (int32_t)v*0x1p-30f;
}
static void check(int n,int d,int count) {
    memset(got,0xac,sizeof got);
    memset(want,0xac,sizeof want);
    for (int p=0;p<count;p++) matmul(want+32+p*d,act+p*n,mat,n,d);
    prefill_matmul(got+32,act,mat,n,d,count);
    CHECK(!memcmp(got,want,sizeof got));
    /* Return to the regular one-position kernel, including its stride. */
    matmul(got+32,act,mat,n,d);
    CHECK(!memcmp(got,want,sizeof got));
}
int main(void) {
    for (int i=0;i<PROMPT*H;i++) act[i]=value();
    for (int i=0;i<ROWS*H;i++) mat[i]=value();
    for (int p=2;p<=PROMPT;p++) check(20,24,p);
    check(D,128,18);
    check(H,16,47);
    check(H,16,64);
    check(D,8,2);
    printf("CELL_BATCH=%d: 67 bitwise comparisons OK\n",CELL_BATCH);
    return 0;
}
