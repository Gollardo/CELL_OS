/* Guard both sides of each allocation. The requested offset is padding
 * before the start / after the end, not accessible vector space. */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <sys/mman.h>
#include <unistd.h>
#define TEST_CLASS8
#define CELL_CLASS8
#define CELL_VMX
#include "qkv.h"

typedef struct { void *base; float *p; size_t len; } Guard;
static Guard guarded(size_t words,int off,int side) {
    size_t page=sysconf(_SC_PAGESIZE);
    size_t size=((words+off)*sizeof(float)+page-1)/page*page;
    char *m=mmap(NULL,size+2*page,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    if (m==MAP_FAILED || mprotect(m+page,size,PROT_READ|PROT_WRITE)) abort();
    float *p=(float *)(m+page);
    return (Guard){m,side?p+size/4-words-off:p+off,size+2*page};
}
static uint32_t seed=47;
static float value(void) {
    seed=1664525u*seed+1013904223u;
    return (float)(seed>>8)/8388608.0f-1.0f;
}
static void run(int n,int d,int padding,int side) {
    Guard a=guarded(n,padding/4,side), b=guarded((size_t)n*d,padding%4,side);
    float ref[d+2], result[d+2];
    float *x=a.p,*w=b.p;
    for (int i=0;i<n;i++) x[i]=value();
    for (int i=0;i<n*d;i++) w[i]=value();
    for (int i=0;i<d+2;i++) ref[i]=result[i]=45.125f;
    for (int i=0;i<d;i++) {
        float s=0;
        for (int j=0;j<n;j++) s+=x[j]*w[i*n+j];
        ref[i+1]=s;
    }
    rows8_kernel(result+1,x,w,n,d);
    if (memcmp(result,ref,sizeof ref)) abort();
    for (int i=1;i<=d;i++) result[i]=123.5f;
    classifier8(result+1,x,w,n,d);
    if (memcmp(result,ref,sizeof ref) || team.classifier) abort();
    if (munmap(a.base,a.len) || munmap(b.base,b.len)) abort();
}
int main(void) {
    int widths[]={1,7,8,12,16,287,288,289,768}, rows[]={1,7,8,9,15,16,17,23,24,33};
    unsigned tests=0;
    for (unsigned i=0;i<sizeof widths/sizeof *widths;i++)
    for (unsigned j=0;j<sizeof rows/sizeof *rows;j++)
    for (int pad=0;pad<8;pad++) for (int side=0;side<2;side++) {
        run(widths[i],rows[j],pad,side);
        tests++;
    }
#ifdef __ALTIVEC__
    if (!class_blocks) abort();
    printf("%lu VMX blocks, ",class_blocks);
#endif
    printf("%u guarded classifier cases, both single and split OK\n",tests);
}
