/* A02-07. Time forward only on the same input sequence as trace.c.
 * Check every output after stopping the clock. No sampling or inner-loop I/O. */
#include "model.h"
#include "sequence.h"
#include <inttypes.h>

static double seconds(void) {
    struct timespec t;
    check(clock_gettime(CLOCK_MONOTONIC,&t)==0,"clock");
    return t.tv_sec+1e-9*t.tv_nsec;
}

int main(int argc, char **argv) {
    check(argc==4,"context MODEL TOKENIZER CHECKS");
    Transformer t={0};
    Tokenizer tok;
    load_model(&t,argv[1]);
    validate_vocab(argv[2]);
    build_tokenizer(&tok,argv[2],VOCAB);
    char prompt[]="Once upon a time";
    int ids[64], n=0;
    encode(&tok,prompt,1,0,ids,&n);
    check(n==5 && t.config.seq_len==256,"replay shape");
    uint64_t sums[4];
    double samples[256];
    for (int window=0;window<4;window++) {
        /* Non-cryptographic checksum over FP32 words, independent of byte
         * order. Acceptance still requires the separate full SHA-256 trace. */
        uint64_t sum=UINT64_C(14695981039346656037);
        for (int pos=64*window;pos<64*(window+1);pos++) {
            int id=pos<n ? ids[pos] : sequence[(pos-n)%64];
            check(id>=0 && id<VOCAB,"token");
            double begin=seconds();
            float *scores=forward(&t,id,pos);
            samples[pos]=seconds()-begin;
            check(samples[pos]>0,"duration");
            for (int i=0;i<VOCAB;i++) {
                uint32_t word;
                check(isfinite(scores[i]),"nonfinite output");
                memcpy(&word,scores+i,4);
                sum=(sum^word)*UINT64_C(1099511628211);
            }
        }
        sums[window]=sum;
    }
    struct rusage ru;
    check(!getrusage(RUSAGE_SELF,&ru),"getrusage");
    FILE *f=fopen(argv[3],"w");
    check(f!=NULL,"open checks");
    for (int i=0;i<4;i++) check(fprintf(f,"%016" PRIx64 "\n",sums[i])==17,"checks");
    check(!fclose(f),"close checks");
    fprintf(stderr,"{\"maxrss_kib\":%ld,\"forward_s\":[",ru.ru_maxrss);
    for (int i=0;i<256;i++) fprintf(stderr,"%s%.9f",i?",":"",samples[i]);
    fputc(']',stderr);
#ifdef CELL_WINDOWS
    write_windows(stderr);
#endif
    fprintf(stderr,"}\n");
    free_tokenizer(&tok);
    free_transformer(&t);
    return 0;
}
