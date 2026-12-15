/* Independent scalar oracle for strided, possibly unaligned attention rows. */
#define _GNU_SOURCE
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#define TEST_VALUES
#include "weighted.h"

static uint32_t seed=73;
static float value(void) {
    seed=1664525u*seed+1013904223u;
    return (float)(seed>>8)/8388608.0f-1.0f;
}

static void test(int len,int dim,int stride,int offset) {
    /* The last value row ends immediately before a guard page for offset 0.
     * Rows are separated by padding that must never enter a dot product. */
    long page=sysconf(_SC_PAGESIZE);
    size_t words=(size_t)(len-1)*stride+dim;
    size_t bytes=((words+offset)*sizeof(float)+page-1)/page*page;
    char *map=mmap(NULL,bytes+2*page,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    if (map==MAP_FAILED || mprotect(map+page,bytes,PROT_READ|PROT_WRITE)) abort();
    float *values=(float *)(map+page+bytes)-offset-words;
    for (size_t j=0;j<words+offset;j++) values[j]=NAN;
    float att[len], out[dim+8] __attribute__((aligned(16))), expected[dim+8];
    int first=4+(offset%2);
    for (int i=0;i<dim+8;i++) expected[i]=out[i]=-17.25f;
    for (int i=0;i<dim;i++) expected[first+i]=0;
    for (int t=0;t<len;t++) {
        att[t]=value();
        for (int i=0;i<dim;i++) {
            values[t*stride+i]=value();
            expected[first+i]+=att[t]*values[t*stride+i];
        }
    }
    if (mprotect(map+page,bytes,PROT_READ)) abort();
    weighted_values(out+first,att,values,len,dim,stride);
    if (memcmp(expected,out,sizeof out)) abort();
    if (munmap(map,bytes+2*page)) abort();
}
int main(void) {
    int lengths[]={1,2,3,4,5,6,7,8,9,31,63,64,65,191,254,255,256};
    int dims[]={1,3,8,47,48,49,64,96,100};
    unsigned count=0;
    for (unsigned i=0;i<sizeof lengths/sizeof *lengths;i++)
    for (unsigned j=0;j<sizeof dims/sizeof *dims;j++)
    for (int k=0;k<3;k++) for (int off=0;off<4;off++) {
        int n=dims[j];
        test(lengths[i],n,k==0?n:(k==1?n+3:6*n),off);
        count++;
    }
#ifdef __ALTIVEC__
    if (!value_blocks) abort();
    printf("%lu VMX blocks, ",value_blocks);
#endif
    printf("%u strided value tests OK\n",count);
}
