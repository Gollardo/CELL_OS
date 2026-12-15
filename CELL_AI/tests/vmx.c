#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#define TEST_VMX
#include "vmx4.h"

/* Protect both adjacent pages, explicitly place x at each end. */
int main(void) {
    long page=sysconf(_SC_PAGESIZE);
    char *map=mmap(NULL,3*page,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);
    if (map==MAP_FAILED || mprotect(map+page,page,PROT_READ|PROT_WRITE)) abort();
    int widths[]={8,12,16,288,768};
    float *buf;
    if (posix_memalign((void **)&buf,128,(768*13+4)*sizeof(float))) abort();
    for (int i=0;i<768*13+4;i++) buf[i]=(i%47-23)*0.1543f;
    unsigned count=0;
    for (int pos=0;pos<2;pos++) for (int off=0;off<4;off++)
    for (int k=0;k<5;k++) for (int rows=4;rows<=13;rows++) {
        int n=widths[k];
        float *x=(float *)(map+page)+(pos ? page/4-n : 0);
        for (int i=0;i<n;i++) x[i]=(i%17-8)*0.1013f;
        float ref[15]={0}, out[15]={0};
        unsigned long before=vmx_blocks;
        scalar_tail(ref+1,x,buf+off,n,rows);
        rows4_kernel(out+1,x,buf+off,n,rows);
        if (vmx_blocks==before || memcmp(ref,out,sizeof ref)) abort();
        count++;
    }
    free(buf);
    if (munmap(map,3*page)) abort();
    printf("%u VMX comparisons with guard pages OK, %lu blocks\n",count,vmx_blocks);
}
