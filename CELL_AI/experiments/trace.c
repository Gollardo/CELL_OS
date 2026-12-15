/* Exact-mode regression. Canonical big-endian tensor stream to sha256sum.
 * No disk copies of the 256-step trace. */
#define TRACE
#include "model.h"
#include <arpa/inet.h>
#include "sequence.h"

static size_t words;
static void observe(const float *p, int n) {
    uint32_t buf[1024];
    while (n > 0) {
        int count = n > 1024 ? 1024 : n;
        for (int i=0; i<count; i++) {
            check(isfinite(p[i]), "nonfinite trace");
            memcpy(buf+i, p+i, 4);
            buf[i] = htonl(buf[i]);
        }
        check(fwrite(buf,4,count,stdout)==(size_t)count,"trace write");
        n-=count; p+=count; words+=count;
    }
}

static void matrices(void) {
    const int ns[] = {1,3,4,7,17,287,288,289,768};
    const int ds[] = {1,3,4,5,7,8,9,16,19,288};
    float *buf = malloc((768*288+8)*sizeof(float));
    float xv[768+4], y[288+2];
    check(buf != NULL,"allocation");
    uint32_t seed = 42;
    for (int i=0;i<768*288+8;i++) {
        seed = 1664525u*seed + 1013904223u;
        buf[i] = ((int)(seed >> 8)-8388608)/8388608.f;
        if (i<768+4) xv[i] = buf[i]*0.317f;
    }
    for (unsigned a=0;a<sizeof ns/sizeof *ns;a++)
    for (unsigned b=0;b<sizeof ds/sizeof *ds;b++)
    for (int shift=0; shift<4; shift++) {
        int n=ns[a], d=ds[b];
        float *w=buf+shift, *x=xv+3-shift;
        y[0]=y[d+1]=123.5f;
        for (int i=1;i<=d;i++) y[i]=NAN;
        matmul(y+1,x,w,n,d);
        check(y[0]==123.5f && y[d+1]==123.5f,"GEMV overrun");
        for (int i=0; i<d; ++i) {
            float sum=0;
            for (int k=0;k<n;k++) sum+=x[k]*w[i*n+k];
            check(!memcmp(&sum, y+1+i,4),"GEMV order");
        }
        observe(y+1,d);
    }
    free(buf);
}
int main(int argc, char **argv) {
    check(argc==4,"trace MODEL TOKENIZER STEPS");
    int steps=atoi(argv[3]);
    check(steps>=0 && steps<=256,"steps");
    matrices();
    if (steps) {
        Transformer t = {0};
        Tokenizer tok;
        load_model(&t, argv[1]);
        validate_vocab(argv[2]);
        build_tokenizer(&tok,argv[2],VOCAB);
        int ids[64], n=0;
        char prompt[]="Once upon a time";
        encode(&tok,prompt,1,0,ids,&n);
        check(n==5,"prompt");
        size_t start = words;
        for (int pos=0;pos<steps;pos++) {
            int id=pos<n ? ids[pos] : sequence[(pos-n)%64];
            check(id>=0 && id<VOCAB,"token");
            float *scores=forward(&t,id,pos);
            observe(scores,VOCAB);
        }
        check(words-start==(size_t)steps*(VOCAB+6*3*288),"trace shape");
        free_tokenizer(&tok);
        free_transformer(&t);
    }
    check(!fflush(stdout),"flush");
    return 0;
}
