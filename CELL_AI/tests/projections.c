/* Compare grouped and alternating individual projections, including GQA shapes. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "qkv.h"
static uint32_t seed=21;
static float value(void) {
    seed=1664525u*seed+1013904223u;
    return (float)(seed>>8)/8388608.0f-1.0f;
}
static void run(int n, int kv, int offset) {
    size_t size=(size_t)n*(n+2*kv);
    float *base=malloc((size+offset)*sizeof(float)), *x=malloc(n*sizeof(float));
    if (!base || !x) abort();
    float *w=base+offset, *wk=w+n*n, *wv=wk+kv*n;
    for (size_t j=0;j<size;++j) w[j]=value();
    for (int j=0;j<n;++j) x[j]=value();
    float a[n+2], b[kv+2], c[kv+2], expected[n];
    for (int i=0;i<3;i++) {
        memset(a,0x55,sizeof a); memset(b,0x55,sizeof b); memset(c,0x55,sizeof c);
        float guard=a[0];
        matmul_qkv(a+1,b+1,c+1,x,w,wk,wv,n,kv);
        if (a[0]!=guard || a[n+1]!=guard || b[0]!=guard || b[kv+1]!=guard
            || c[0]!=guard || c[kv+1]!=guard) abort();
        for (int t=0;t<3;t++) {
            float *actual=t==0?a+1:t==1?b+1:c+1;
            float *matrix=t==0?w:t==1?wk:wv;
            int d=t==0?n:kv;
            for (int r=0;r<d;r++) {
                float sum=0;
                for (int j=0;j<n;j++) sum+=matrix[r*n+j]*x[j];
                expected[r]=sum;
            }
            if (memcmp(expected,actual,d*sizeof(float))) abort();
        }
        /* An ordinary dispatch must not repeat the preceding K/V job. */
        b[1]=c[1]=guard;
        matmul(a+1,x,w,n,n);
        if (b[1]!=guard || c[1]!=guard) abort();
        x[0]=value();
    }
    free(base); free(x);
}
int main(void) {
    int sizes[][2]={{3,1},{8,4},{8,8},{9,9},{31,13},{64,8},{288,96},{288,288}};
    for (int i=0;i<8;i++) for (int k=0;k<4;k++) run(sizes[i][0],sizes[i][1],k);
    puts("96 QKV and 96 following standalone GEMVs OK");
}
