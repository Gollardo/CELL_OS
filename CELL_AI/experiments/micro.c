/* Linux PPE. Compile with -maltivec -mno-vsx -fno-tree-vectorize.
 * All worker threads exist before the timing window. No heap work in kernels. */
#define _GNU_SOURCE
#include <altivec.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef __vector float vf;
typedef __vector unsigned int vu;
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "check failed at %d\n", __LINE__); exit(1); } } while (0)
#define BARRIER() __asm__ volatile("" ::: "memory")
static double stamp(void) {
    struct timespec ts;
    CHECK(!clock_gettime(CLOCK_MONOTONIC, &ts));
    return ts.tv_sec + 1e-9*ts.tv_nsec;
}
enum op { SCALAR, SIMD, READ, CHASE, GEMV };
typedef struct {
    enum op op;
    int cpu, count, cols, repeat;
    float *data, *x, *y;
    pthread_barrier_t *barrier;
    double start, end, result;
} Job;

#define FP_LOOP(T, A, B) \
    T a = A, b = a+a, c = b+a, d = c+a, e = d+a, f = e+a, g = f+a, h = g+a; \
    T gain = B, offset = A; \
    for (int i=0; i<j->repeat; ++i) { \
        a = a*gain + offset; b = b*gain + offset; c = c*gain + offset; d = d*gain + offset; \
        e = e*gain + offset; f = f*gain + offset; g = g*gain + offset; h = h*gain + offset; \
    } \
    T sum = ((a+b)+(c+d))+((e+f)+(g+h))

__attribute__((noinline)) static float scalar(Job *j) {
    FP_LOOP(float, j->data[0], j->data[1]);
    return sum;
}
__attribute__((noinline)) static float simd(Job *j) {
    FP_LOOP(vf, vec_splats(j->data[0]), vec_splats(j->data[1]));
    return sum[0]+sum[1]+sum[2]+sum[3];
}
__attribute__((noinline)) static unsigned stream(Job *j) {
    vu a = vec_splats(0u), b = a, c = a, d = a;
    unsigned *p = (unsigned *)j->data;
    for (int k=0; k<j->repeat; k++) {
        BARRIER();
        for (int i=0; i<j->count; i+=16) {
            a = vec_xor(a, vec_ld(0,p+i));
            b = vec_xor(b, vec_ld(16,p+i));
            c = vec_xor(c, vec_ld(32,p+i));
            d = vec_xor(d, vec_ld(48,p+i));
        }
    }
    a = vec_xor(vec_xor(a,b),vec_xor(c,d));
    return a[0]^a[1]^a[2]^a[3];
}
__attribute__((noinline)) static unsigned chase(Job *j) {
    unsigned *p = (unsigned *)j->data, idx=0;
    for (int k=0; k<j->repeat; ++k) idx = p[idx];
    return idx;
}
__attribute__((noinline)) static double gemv(Job *j) {
    int n = j->cols, rows = j->count/n;
    for (int k=0; k<j->repeat; k++) {
        BARRIER();
        for (int i=0; i<rows; ++i) {
            float s=0;
            for (int col=0; col<n; ++col) s += j->data[i*n+col]*j->x[col];
            j->y[i] = s;
        }
    }
    double v = 0;
    for (int i=0; i<rows; ++i) v += j->y[i];
    return v;
}
static void *worker(void *opaque) {
    Job *j = opaque;
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(j->cpu, &set);
    CHECK(!pthread_setaffinity_np(pthread_self(), sizeof set, &set));
    pthread_barrier_wait(j->barrier);
    j->start = stamp();
    switch (j->op) {
        case SCALAR: j->result = scalar(j); break;
        case SIMD: j->result = simd(j); break;
        case READ: j->result = stream(j); break;
        case CHASE: j->result = chase(j); break;
        case GEMV: j->result = gemv(j); break;
    }
    j->end = stamp();
    CHECK(isfinite(j->result));
    return NULL;
}
static uint32_t random_state = 42;
static uint32_t next(void) {
    random_state ^= random_state << 13;
    random_state ^= random_state >> 17;
    random_state ^= random_state << 5;
    return random_state;
}
/* Fisher-Yates over 128-byte lines, linked into one cycle. */
static void cycle(unsigned *p, int count) {
    int n = count/32;
    unsigned *idx = malloc(n*sizeof(*idx));
    CHECK(idx);
    for (int i=0; i<n; ++i) idx[i] = 32*i;
    for (int i=n-1; i>0; --i) {
        unsigned a = next()%(i+1), tmp = idx[i];
        idx[i] = idx[a];
        idx[a] = tmp;
    }
    for (int i=0; i<n; ++i) p[idx[i]] = idx[(i+1)%n];
    free(idx);
}
static void run(enum op op, int threads, int count, int cols, int repeat, int samples) {
    const char *names[] = {"scalar","vmx","read","chase","gemv"};
    Job j[2] = {0};
    pthread_t tid[2];
    pthread_barrier_t barrier;
    CHECK(!pthread_barrier_init(&barrier, NULL, threads));
    for (int i=0; i<threads; ++i) {
        Job *w = j+i;
        w->cpu = i; w->op = op; w->barrier = &barrier;
        w->repeat = repeat; w->cols = cols; w->count = count/threads;
        CHECK(!posix_memalign((void **)&w->data,128,w->count*sizeof(float)));
        if (op == CHASE) cycle((unsigned *)w->data, w->count);
        else if (op == READ) {
            for (int k=0; k<w->count; ++k) ((unsigned *)w->data)[k]=next();
        } else {
            for (int k=0; k<w->count; ++k) w->data[k] = (k%31-15)/16.f;
            w->data[0]=0.001f; w->data[1]=0.999999f;
        }
        if (op==GEMV) {
            w->x=malloc(cols*sizeof(float));
            w->y=malloc(w->count/cols*sizeof(float));
            CHECK(w->x && w->y);
            for (int k=0; k<cols; ++k) w->x[k] = (k%11-5)/8.f;
        }
    }
    double first = 0;
    for (int r=0; r<=samples; r++) {
        for (int i=0; i<threads; ++i) CHECK(!pthread_create(tid+i,NULL,worker,j+i));
        for (int i=0; i<threads; ++i) CHECK(!pthread_join(tid[i],NULL));
        double t0=j->start, t1=j->end, result=j->result;
        if (threads==2) {
            t0=fmin(t0,j[1].start); t1=fmax(t1,j[1].end); result+=j[1].result;
        }
        if (!r) { first = result; continue; }  /* untimed in statistics */
        CHECK(first == result && t1>t0);
        double work = op == CHASE ? repeat : op == READ ? 4.0*repeat*count :
            op == GEMV ? 2.0*repeat*count : 16.0*threads*repeat*(op == SIMD ? 4 : 1);
        double value = op == CHASE ? (t1-t0)*1e9/work : work/1e9/(t1-t0);
        printf("{\"op\":\"%s\",\"threads\":%d,\"bytes\":%d,\"cols\":%d,"
               "\"repeat\":%d,\"sample\":%d,\"seconds\":%.9f,\"value\":%.7f,"
               "\"check\":%.10g}\n", names[op],threads,4*count,cols,repeat,r,t1-t0,value,result);
    }
    for (int i=0; i<threads; ++i) { free(j[i].data); free(j[i].x); free(j[i].y); }
    pthread_barrier_destroy(&barrier);
}
int main(int argc, char **argv) {
    int smoke = argc == 2 && !strcmp(argv[1],"smoke");
    if (argc != 1 && !smoke) return 2;
    int n = smoke ? 1 : 5;
    for (int t=1; t<=2; t++) {
        run(SCALAR,t,64,0,smoke?100:2000000,n);
        run(SIMD,t,64,0,smoke?100:2000000,n);
        run(READ,t,smoke?4096:4194304,0,smoke?1:7,n);
        run(GEMV,t,288*(smoke?16:32000),288,smoke?1:2,n);
    }
    int sizes[] = {4096,65536,4194304};
    for (int k=0;k<3;k++) {
        run(CHASE,1,sizes[k],0,smoke?100:500003,n);
        if (k<2) run(READ,1,sizes[k],0,smoke?1:67108864/sizes[k]+1,n);
    }
    int rows[] = {8,288,768,4096};
    for (int k=0;k<4;k++) run(GEMV,1,288*rows[k],288,smoke?1:9216000/(288*rows[k]),n);
    run(GEMV,1,768*288,768,smoke?1:41,n);
}
