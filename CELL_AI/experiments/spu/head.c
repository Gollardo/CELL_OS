/* A03-03. Recompute just the output projection after the same five prompt tokens.
 * Each backend sees the identical activation vector and original mapped weights.
 * The probe never substitutes SPU outputs in the generator. */
#include "engine.h"
#include "model.h"
#include "original.h"
#include <math.h>

_Static_assert((int)VOCAB % ROWS==0,"whole tiles");
static float result[VOCAB],expected[VOCAB],previous[VOCAB];

static uint64_t project(int n,int rep,float *x,float *w) {
    Worker workers[MAX_SPU];
    Startup s=start_workers(workers,n,rep);
    for (int i=0;i<n;i++) {
        Block *b=workers[i].data;
        memset(b->guard1,0xa5,sizeof b->guard1);
        memset(b->guard2,0xa5,sizeof b->guard2);
        send_word(workers+i,1);
        send_address(workers+i,b);
        send_address(workers+i,b->y);
    }
    uint64_t t=now();
    for (int i=0;i<n;i++) memcpy(workers[i].data->x,x,WIDTH*sizeof(float));
    for (int offset=0;offset<VOCAB;offset+=n*ROWS) {
        int count=(VOCAB-offset)/ROWS;
        if (count>n) count=n;
        for (int i=0;i<count;i++) {
            Block *b=workers[i].data;
            memcpy(b->w,w+(offset+i*ROWS)*WIDTH,sizeof b->w);
            __sync_synchronize();
            send_word(workers+i,1);
        }
        for (int i=0;i<count;i++) {
            expect(workers+i,1);
            __sync_synchronize();
            Block *b=workers[i].data;
            for (int row=0;row<ROWS;row++) result[offset+i*ROWS+row]=b->y[row][0];
        }
    }
    uint64_t elapsed=now()-t;
    for (int i=0;i<n;i++) for (int k=0;k<32;k++)
        REQUIRE(workers[i].data->guard1[k]==0xa5a5a5a5u &&
                workers[i].data->guard2[k]==0xa5a5a5a5u);
    REQUIRE(__builtin_popcount(s.mask)==n);
    stop_workers(workers,n);
    return elapsed;
}
#if SPU_PHASE >= 4
#include "tiles.h"
#endif
#if SPU_PHASE >= 5
#include "direct.h"
#endif
#ifdef SPU_DISPATCH_TEST
static const char *names[]={"ref","class8","spu6p64","spu6q64","spu6tail","spu6w11","spu6w6","spu6w3"};
#else
static const char *names[]={"ref","class8","spu1","spu6",
#if SPU_PHASE == 4
    "spu6b1","spu6b4","spu6b16","spu6b64",
#elif SPU_PHASE == 5
    "spu6b64","spu1d64","spu6d64",
#elif SPU_PHASE >= 6
    "spu6b64","spu1m64","spu6m64",
#if SPU_PHASE == 7
    "spu1r64","spu2r64","spu3r64","spu4r64","spu5r64","spu6r64",
#elif SPU_PHASE == 8
    "spu1p64","spu2p64","spu3p64","spu4p64","spu5p64","spu6p64",
#endif
#endif
};
#endif
enum { VERSIONS=sizeof names/sizeof names[0] };
static void dump_tensor(const char *file,float *p) {
    FILE *f=fopen(file,"wb");
    REQUIRE(f && fwrite(p,sizeof(float),VOCAB,f)==VOCAB && !fclose(f));
}
static void measure_head(int id,int round,float *x,float *w) {
    memset(result,0xff,sizeof result);
    uint64_t ns;
    int commands=0;
#ifdef SPU_DISPATCH_TEST
    int counts[TEAM]={0};
    uint64_t start_ns=0;
    Startup startup={0};
#endif
    if (id<2) {
        uint64_t t=now();
        if (id==0) original_matmul(result,x,w,WIDTH,VOCAB);
        else classifier8(result,x,w,WIDTH,VOCAB);
        ns=now()-t;
        REQUIRE(!memcmp(result,expected,sizeof result));
    } else {
#ifdef SPU_DISPATCH_TEST
        const int policies[]={ORIGINAL,ORIGINAL,TAIL,11,6,3};
        Worker team[TEAM];
        uint64_t t0=now();
        startup=open_stream(team,TEAM,round,id==2?2:3);
        uint64_t t=now();
        start_ns=t-t0;
        commands=scheduled(team,TEAM,x,result,policies[id-2],counts);
        ns=now()-t;
        check_stream();
        for (int i=0;i<VOCAB;i++) for (int k=1;k<4;k++)
            REQUIRE(output.logits[i][k]==result[i]);
        stop_workers(team,TEAM);
#else
        if (id<4) {
            ns=project(id==2?1:6,round,x,w);
            commands=VOCAB/ROWS;
        }
#if SPU_PHASE == 4
        else {
            const int widths[]={1,4,16,64};
            ns=tiled(6,round,widths[id-4],x,w,&commands);
        }
#elif SPU_PHASE >= 5
        else if (id==4) ns=tiled(6,round,64,x,w,&commands);
        else if (id<=6) ns=direct(id==5?1:6,round,x,&commands,0);
        else ns=direct(id-6,round,x,&commands,SPU_PHASE==8?2:1);
#endif
#endif
        if (!round && id==2) {
            memcpy(previous,result,sizeof result);
            dump_tensor("spu.logits",result);
        } else REQUIRE(!memcmp(result,previous,sizeof result));
    }
    int winner=0,truth=0,different=0;
    double max_abs=0,sum=0;
    for (int i=0;i<VOCAB;i++) {
        REQUIRE(isfinite(result[i]) && isfinite(expected[i]));
        double e=fabs((double)expected[i]-result[i]);
        if (e>max_abs) max_abs=e;
        sum+=e;
        different+=e>0;
        if (result[i]>result[winner]) winner=i;
        if (expected[i]>expected[truth]) truth=i;
    }
    if (round) {

        printf("{");
#ifdef SPU_DISPATCH_TEST
        printf("\"start_ns\":%llu,\"echo_ns\":%llu,\"mask\":%u,\"counts\":[%d,%d,%d,%d,%d,%d],",
               (unsigned long long)start_ns,(unsigned long long)startup.echo,startup.mask,
               counts[0],counts[1],counts[2],counts[3],counts[4],counts[5]);
#endif
        printf("\"round\":%d,\"backend\":\"%s\",\"ns\":%llu,\"commands\":%d,\"different\":%d,"
               "\"max_abs\":%.12g,\"mean_abs\":%.12g,\"argmax\":%d,\"reference_id\":%d}\n",
               round,names[id],(unsigned long long)ns,commands,different,max_abs,sum/VOCAB,winner,truth);
    }
}
int main(int argc,char **argv) {
    REQUIRE(argc==3);
    alarm(40);
    Transformer t={0};
    Tokenizer tok;
    load_model(&t,argv[1]);
    validate_vocab(argv[2]);
    build_tokenizer(&tok,argv[2],VOCAB);
    int ids[64],count=0;
    char prompt[]="Once upon a time";
    encode(&tok,prompt,1,0,ids,&count);
    REQUIRE(count==5);
    for (int p=0;p<count;p++) forward(&t,ids[p],p);
    memcpy(expected,t.state.logits,sizeof expected);
    dump_tensor("ppe.logits",expected);
#if SPU_PHASE == 5
    pack_matrix(t.weights.wcls);
#elif SPU_PHASE >= 6
    map_matrix(&t);
#endif
#ifdef SPU_DISPATCH_TEST
    int rounds=48;
#else
    int rounds=VERSIONS<5?5:VERSIONS;
#endif
    for (int r=0;r<=rounds;r++) for (int j=0;j<VERSIONS;j++)
        measure_head((j+r)%VERSIONS,r,t.state.x,t.weights.wcls);
    struct rusage usage;
    REQUIRE(!getrusage(RUSAGE_SELF,&usage));
    fprintf(stderr,"Head test peak RSS %ld KiB\n",usage.ru_maxrss);
#if SPU_PHASE == 5
    REQUIRE(!memcmp(packed,t.weights.wcls,MATRIX_BYTES));
    free(packed);
#endif
    free_tokenizer(&tok);
    free_transformer(&t);
    return 0;
}
