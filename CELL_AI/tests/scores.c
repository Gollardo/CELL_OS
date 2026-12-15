/* Independent scalar oracle for strided, possibly unaligned attention rows. */
#define _GNU_SOURCE
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "scores4.h"

static uint32_t seed=73;
static float value(void) {
    seed=1664525u*seed+1013904223u;
    return (float)(seed>>8)/8388608.0f-1.0f;
}

static void test(int len,int dim,int stride,int offset) {
    /* The last key ends immediately before a guard page for offset 0.
     * Rows are separated by padding that must never enter a dot product. */
    long page=sysconf(_SC_PAGESIZE);
    size_t words=(size_t)(len-1)*stride+dim;
    size_t bytes=((words+offset)*sizeof(float)+page-1)/page*page;
    char *map=mmap(NULL,bytes+2*page,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    if (map==MAP_FAILED || mprotect(map+page,bytes,PROT_READ|PROT_WRITE)) abort();
    float *keys=(float *)(map+page+bytes)-offset-words;
    for (size_t j=0;j<words+offset;j++) keys[j]=NAN;
    float q[dim], out[len+2], expected[len+2];
    for (int j=0;j<dim;j++) q[j]=value();
    for (int i=0;i<len+2;i++) expected[i]=out[i]=-17.25f;
    for (int t=0;t<len;t++) {
        float sum=0;
        for (int j=0;j<dim;j++) {
            keys[t*stride+j]=value();
            sum+=q[j]*keys[t*stride+j];
        }
        expected[t+1]=sum/sqrtf(dim);
    }
    if (mprotect(map+page,bytes,PROT_READ)) abort();
    scores4(out+1,q,keys,len,dim,stride);
    if (memcmp(expected,out,sizeof out)) abort();
    if (munmap(map,bytes+2*page)) abort();
}
int main(void) {
    int lengths[]={1,2,3,4,5,6,7,8,9,31,63,64,65,191,254,255,256};
    int dims[]={1,3,8,47,48,49,64};
    unsigned count=0;
    for (unsigned i=0;i<sizeof lengths/sizeof *lengths;i++)
    for (unsigned j=0;j<sizeof dims/sizeof *dims;j++)
    for (int k=0;k<3;k++) for (int off=0;off<4;off++) {
        int n=dims[j];
        test(lengths[i],n,k==0?n:(k==1?n+3:6*n),off);
        count++;
    }
    printf("%u strided score tests OK\n",count);
}
