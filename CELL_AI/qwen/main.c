/* Fixed Qwen2.5-Coder-0.5B-Instruct BF16 stream, float32 arithmetic.
 * Load one tensor at a time. Prompt positions share each matrix read. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "model_index.h"

#define CHECK(x) do { if (!(x)) { fprintf(stderr,"Qwen check %d: %s (%d)\n",__LINE__,#x,errno); exit(2); } } while(0)
enum { D=896, H=4864, K=128, HEAD=64, L=24, V=151936, PROMPT=64, NEW=32, CTX=PROMPT+NEW,
       CHUNK=4800, MAXW=D*H };
#ifdef CELL_MULTI
#if !defined(CELL_METER) || CELL_PACKED != 2 || CELL_QUAD != 2
#error "batching requires the metered four-lane SPU path"
#endif
#include "stream/lanes.h"
#ifdef CELL_RANK
#include "stream/rank.h"
static struct Ranking ranking;
#endif
#else
enum { ROW_CAP=PROMPT, KV_CAP=CTX };
#endif
#define ALIGNED __attribute__((aligned(128)))
static unsigned char packed[2*MAXW] ALIGNED;
static float weights[MAXW] ALIGNED, logits[V] ALIGNED;
static float x[ROW_CAP][D] ALIGNED, z[ROW_CAP][D] ALIGNED, q[ROW_CAP][D] ALIGNED;
static float tmp[ROW_CAP][D] ALIGNED, proj[ROW_CAP][D] ALIGNED;
static float gate[ROW_CAP][H] ALIGNED, up[ROW_CAP][H] ALIGNED;
static float keys[L][KV_CAP][K] ALIGNED, values[L][KV_CAP][K] ALIGNED;
static float layer_end[L][D];
static int fd;
static double io,unpack,body,head,head_io,head_unpack;
static uint64_t bytes;
static double tick(void) {
    struct timespec t;
    CHECK(!clock_gettime(CLOCK_MONOTONIC,&t));
    return t.tv_sec+1e-9*t.tv_nsec;
}
static double tick_cpu(void) {
    struct timespec t;
    CHECK(!clock_gettime(CLOCK_PROCESS_CPUTIME_ID,&t));
    return t.tv_sec+1e-9*t.tv_nsec;
}
#ifdef OPT
#define CELL_CLASS8
#define CELL_VMX
#include "smt.h"
#ifdef CELL_BATCH
#include "stream/prefill.h"
#endif
#else
static void matmul(float *out,float *a,float *w,int n,int rows) {
    for (int i=0;i<rows;i++) {
        float s=0;
        for (int j=0;j<n;j++) s+=w[(size_t)i*n+j]*a[j];
        out[i]=s;
    }
}
#endif
#ifdef OFFLOAD
#include "spu_head.h"
#endif

#ifdef UNPACK_VMX
#include "expand.h"
#endif

#ifdef CELL_STREAM
#include "stream/loader.h"
#else
static void load(unsigned start,int count) {
    CHECK(count>0 && count<=MAXW && (uint64_t)start+2u*count<=MODEL_BYTES);
    double t=tick();
    for (int done=0;done<2*count;) {
        ssize_t got=pread(fd,packed+done,(size_t)(2*count-done),(off_t)start+done);
        if (got<0 && errno==EINTR) continue;
        CHECK(got>0);
        done+=(int)got;
    }
    bytes+=2u*count;
    double b=tick();
    io+=b-t;
#ifdef UNPACK_VMX
    CHECK(!(count%8));
    expand_bf16(packed,weights,count);
#else
    for (int i=0;i<count;i++) {
        uint32_t bits=((uint32_t)packed[2*i+1]<<24)|((uint32_t)packed[2*i]<<16);
        memcpy(weights+i,&bits,sizeof bits);
    }
#endif
    unpack+=tick()-b;
}

#endif

static void normalize(float *dst,float *a) {
    float s=0;
    for (int j=0;j<D;j++) s+=a[j]*a[j];
    float scale=1.0f/sqrtf(s/D+1e-6f);
    for (int j=0;j<D;j++) dst[j]=(a[j]*scale)*weights[j];
}

static void rope(float *a,int width,int pos) {
    for (int i=0;i<HEAD/2;i++) {
        float phase=pos*powf(1000000.0f,-(float)i/(HEAD/2));
        float co=cosf(phase),si=sinf(phase);
        for (int j=i;j<width;j+=HEAD) {
            float u=a[j],v=a[j+HEAD/2];
            a[j]=u*co-v*si;
            a[j+HEAD/2]=u*si+v*co;
        }
    }
}

static void attention(float key[][K],float value[][K],int p,int pos) {
    rope(q[p],D,pos);
    rope(key[pos],K,pos);
    for (int h=0;h<14;h++) {
        int base=(h/7)*HEAD;
        float a[CTX],hi=-INFINITY,total=0;
        for (int t=0;t<=pos;t++) {
            float sum=0;
            for (int i=0;i<HEAD;i++) sum+=q[p][h*HEAD+i]*key[t][base+i];
            a[t]=sum*0.125f;
            if (a[t]>hi) hi=a[t];
        }
        for (int t=0;t<=pos;t++) total+=(a[t]=expf(a[t]-hi));
        for (int t=0;t<=pos;t++) a[t]/=total;
        for (int i=0;i<HEAD;i++) {
            float sum=0;
            for (int t=0;t<=pos;t++) sum+=a[t]*value[t][base+i];
            tmp[p][h*HEAD+i]=sum;
        }
    }
}

static void linear(unsigned offset,float *dst,float *act,int in,int out,int count) {
    load(offset,in*out);
    double t=tick();
#ifdef CELL_QUAD
    if (count>1 || CELL_QUAD==2) quad_matmul(dst,act,in,out,count);
    else
#elif defined(CELL_BATCH)
    if (count>1) prefill_matmul(dst,act,weights,in,out,count);
    else
#endif
        for (int i=0;i<count;i++) matmul(dst+i*out,act+i*in,weights,in,out);
    body+=tick()-t;
}

static void biased(const unsigned *entry,float *dst,int width,int n) {
    linear(entry[0],dst,&z[0][0],D,width,n);
    load(entry[1],width);
    for (int i=0;i<n;i++) for (int j=0;j<width;j++) dst[i*width+j]+=weights[j];
}

static int argmax(const float *scores);

#ifdef CELL_MULTI
#include "stream/lane_math.h"
static void forward_frame(const struct Frame *f,int result[LANES]) {
    const int *ids=f->input;
    int n=f->rows;
    CHECK(n>0 && n<=ROW_CAP && f->active>=1 && f->active<=LANES);
#else
static int forward(const int *ids,int n,int pos) {
    CHECK(n>0 && n<=PROMPT && pos>=0 && pos+n<=CTX);
#endif
    for (int p=0;p<n;p++) {
        CHECK(ids[p]>=0 && ids[p]<V);
        load(EMBED_OFFSET+2*D*ids[p],D);
        memcpy(x[p],weights,D*sizeof(float));
    }
    for (int l=0;l<L;l++) {
        const unsigned *w=index_table[l];
        load(w[0],D);
        for (int p=0;p<n;p++) normalize(z[p],x[p]);
        biased(w+1,&q[0][0],D,n);
#ifdef CELL_MULTI
        biased(w+3,&frame_keys[0][0],K,n);
        biased(w+5,&frame_values[0][0],K,n);
        scatter_kv(f,l);
#else
        biased(w+3,&keys[l][pos][0],K,n);
        biased(w+5,&values[l][pos][0],K,n);
        for (int p=0;p<n;p++) attention(keys[l],values[l],p,pos+p);
#endif
        linear(w[7],&proj[0][0],&tmp[0][0],D,D,n);
        load(w[8],D);
        for (int p=0;p<n;p++) {
            for (int j=0;j<D;j++) x[p][j]+=proj[p][j];
            normalize(z[p],x[p]);
        }
        linear(w[9],&gate[0][0],&z[0][0],D,H,n);
        linear(w[10],&up[0][0],&z[0][0],D,H,n);
        for (int p=0;p<n;p++) for (int j=0;j<H;j++) {
            float g=gate[p][j];
            gate[p][j]=(g/(1+expf(-g)))*up[p][j];
        }
        linear(w[11],&proj[0][0],&gate[0][0],H,D,n);
        for (int p=0;p<n;p++) for (int j=0;j<D;j++) x[p][j]+=proj[p][j];
#ifdef CELL_MULTI
        for (int a=0;a<f->active;a++) memcpy(lane_state[a][l],x[f->last[a]],D*sizeof(float));
#else
        memcpy(layer_end[l],x[n-1],D*sizeof(float));
#endif
    }
    load(NORM_OFFSET,D);
#ifdef CELL_MULTI
    for (int a=0;a<f->active;a++) normalize(z[a],x[f->last[a]]);
#else
    normalize(z[0],x[n-1]);
#endif
    double i0=io,u0=unpack;
#ifdef CELL_RANK
    if (ranking.selected) rank_begin(&ranking,packed);
#endif
    for (int r=0;r<V;r+=CHUNK) {
        int count=V-r<CHUNK?V-r:CHUNK;
        load(EMBED_OFFSET+2*D*r,D*count);
#ifdef CELL_RANK
        if (ranking.selected) continue;
#endif
        double t=tick();
#ifdef CELL_MULTI
        score_lanes(f->active,r,count);
#elif defined(OFFLOAD)
        classify(logits+r,z[0],count);
#elif defined(OPT)
        classifier8(logits+r,z[0],weights,D,count);
#else
        matmul(logits+r,z[0],weights,D,count);
#endif
        head+=tick()-t;
    }
    head_io+=io-i0;
    head_unpack+=unpack-u0;
#ifdef CELL_RANK
    rank_finish(f,&ranking,result);
#elif defined(CELL_MULTI)
    for (int a=0;a<f->active;a++) result[a]=argmax(lane_logits[a]);
#else
    return argmax(logits);
#endif
}

static int argmax(const float *scores) {
    int winner=0;
    for (int i=0;i<V;i++) {
        CHECK(isfinite(scores[i]));
        if (scores[i]>scores[winner]) winner=i;
    }
    return winner;
}

static void dump(FILE *file,const float *src,int count) {
    uint32_t buf[1024];
    for (int b=0;b<count;b+=1024) {
        int n=count-b<1024?count-b:1024;
        for (int j=0;j<n;j++) {
            CHECK(isfinite(src[b+j]));
            memcpy(&buf[j],src+b+j,4);
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
            buf[j]=__builtin_bswap32(buf[j]);
#endif
        }
        CHECK(fwrite(buf,4,n,file)==(size_t)n);
    }
}

#ifdef CELL_STREAM
#include "stream/driver.h"
#else
int main(int argc,char **argv) {
    CHECK(argc==4);
    int input[PROMPT],n=0,id,limit=atoi(argv[3]);
    CHECK(limit>=1 && limit<=NEW);
    FILE *f=fopen(argv[2],"r");
    CHECK(f);
    while (fscanf(f,"%d",&id)==1) {
        CHECK(n<PROMPT && id>=0 && id<V);
        input[n++]=id;
    }
    CHECK(feof(f) && n && !fclose(f));
    fd=open(argv[1],O_RDONLY|O_CLOEXEC);
    struct stat st;
    CHECK(fd>=0 && fstat(fd,&st)==0 && st.st_size==MODEL_BYTES);
    FILE *out=fopen("steps.logits","wb"),*states=fopen("steps.hidden","wb");
    CHECK(out && states);
    double init=tick();
#ifdef OFFLOAD
    begin_spu();
#endif
    double setup=tick()-init;
    for (int i=0;i<limit;i++) {
        io=unpack=body=head=head_io=head_unpack=0;
        bytes=0;
        double t=tick(),cpu=tick_cpu();
        id=i?forward(&id,1,n+i-1):forward(input,n,0);
        double elapsed=tick()-t;
        cpu=tick_cpu()-cpu;
        struct rusage ru;
        CHECK(!getrusage(RUSAGE_SELF,&ru));
        printf("{\"step\":%d,\"prompt\":%d,\"id\":%d,\"seconds\":%.9f,\"cpu\":%.9f,"
               "\"io\":%.9f,\"unpack\":%.9f,\"body\":%.9f,\"head\":%.9f,"
               "\"head_io\":%.9f,\"head_unpack\":%.9f,\"setup\":%.9f,\"bytes\":%llu,"
               "\"rss_kib\":%ld,\"minor\":%ld,\"major\":%ld}\n",
               i,n,id,elapsed,cpu,io,unpack,body,head,head_io,head_unpack,setup,
               (unsigned long long)bytes,ru.ru_maxrss,ru.ru_minflt,ru.ru_majflt);
        fflush(stdout);
        dump(out,logits,V);
        dump(states,&layer_end[0][0],L*D);
        if (id==151645 || id==151643) break;
    }
#ifdef OFFLOAD
    stop_workers(pool,6);
#endif
    CHECK(!fclose(out) && !fclose(states) && !close(fd));
    return 0;
}
#endif
