/* A02-04D. Same pair of pthread barriers with no useful work, and
 * the same 3 independent 288x288 FP32 matrices with 3 vs 1 launches. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <sys/resource.h>
#include <time.h>
#include "qkv.h"

enum { DIM=288, SIZE=DIM*DIM, WORK=3*SIZE };
static float base[WORK+3] __attribute__((aligned(128)));
static float x[DIM], out[3*DIM], reference[3*DIM];
static double now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) abort();
    return t.tv_sec+1e-9*t.tv_nsec;
}
static void run(int round,int kind,int count) {
    float *q=base+3, *k=q+SIZE, *v=k+SIZE;
    struct rusage prev,post;
    if (getrusage(RUSAGE_SELF,&prev)) abort();
    double start=now();
    for (int i=0;i<count;i++) {
        if (!kind) {
            team.rows=team.kv_rows=0;
            team.cols=DIM;
            team.out=out;
            team.x=x;
            team.w=q;
            barrier(&team.launch);
            barrier(&team.done);
        } else if (kind==1) {
            matmul(out,x,q,DIM,DIM);
            matmul(out+DIM,x,k,DIM,DIM);
            matmul(out+2*DIM,x,v,DIM,DIM);
        } else {
            matmul_qkv(out,out+DIM,out+2*DIM,x,q,k,v,DIM,DIM);
        }
    }
    double elapsed=now()-start;
    if (getrusage(RUSAGE_SELF,&post) || elapsed<=0) abort();
    if (kind && memcmp(out,reference,sizeof out)) abort();
    if (round) printf("{\"round\":%d,\"mode\":\"%s\",\"count\":%d,\"seconds\":%.9f,"
                      "\"voluntary\":%ld,\"involuntary\":%ld}\n",
                      round,kind==0?"empty":kind==1?"separate":"grouped",
                      count,elapsed,post.ru_nvcsw-prev.ru_nvcsw,post.ru_nivcsw-prev.ru_nivcsw);
}
int main(int argc,char **argv) {
    int smoke=argc==2 && !strcmp(argv[1],"smoke");
    if (argc!=1 && !smoke) return 2;
    for (int i=0;i<WORK;i++) base[i+3]=(i%79-38)*0.022f;
    for (int i=0;i<DIM;i++) x[i]=(i%31-13)*0.033f;
    rows4_kernel(reference,x,base+3,DIM,3*DIM);
    start_team();
    for (int r=0;r<=(smoke?1:6);r++) {
        int n=(smoke||!r)?2:408;
        run(r,0,(smoke||!r)?10:2924);
        run(r,1+(r%2),n);
        run(r,2-(r%2),n);
    }
}
