/* Linux PPE controller. Unprivileged spufs only. No fixed affinity or MMIO. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#include "image.h"

enum { MAX_SPU=6, ECHO=128, BATCH=256, ROWS=8, WIDTH=288 };
typedef struct {
    float x[WIDTH], w[ROWS][WIDTH];
    uint32_t guard1[32];
    float y[ROWS][4];
    uint32_t guard2[32];
} Block;
typedef struct {
    int fd, tx, rx;
    pthread_t tid;
    Block *data;
} Worker;

_Static_assert(sizeof(image)==272 && sizeof(image)<4096, "SPU text");
_Static_assert(sizeof(float)==4 && sizeof(void *)==8, "PPE ABI");
_Static_assert(__builtin_offsetof(Block,guard1)==10368, "DMA GET");
_Static_assert(__builtin_offsetof(Block,y)%128==0 && sizeof(((Block*)0)->y)==128, "DMA PUT");
static Block blocks[MAX_SPU] __attribute__((aligned(128)));

static void fail(const char *msg) {
    perror(msg);
    _exit(2);
}
#define REQUIRE(expr) do { if (!(expr)) {fprintf(stderr,"failed at %d: %s\n",__LINE__,#expr); _exit(3);} } while (0)

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) fail("clock");
    return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}
static int channel(int fd,const char *name,int flags) {
    int c=openat(fd,name,flags|O_CLOEXEC);
    if (c<0) fail(name);
    return c;
}
static void send_word(Worker *w,uint32_t v) {
    if (write(w->tx,&v,4)!=4) fail("wbox");
}
static void send_address(Worker *w,void *ptr) {
    uintptr_t ea=(uintptr_t)ptr;
    REQUIRE(!(ea&127));
    send_word(w,(uint32_t)(ea>>32));
    send_word(w,(uint32_t)ea);
}
static void expect(Worker *w,uint32_t value) {
    uint32_t got;
    if (read(w->rx,&got,4)!=4) fail("ibox");
    REQUIRE(got==value);
}
static void *run(void *arg) {
    Worker *w=arg;
    uint32_t pc=0,event=0;
    long s=syscall(SYS_spu_run,w->fd,&pc,&event);
    if (s<0) fail("spu_run");
    if (s!=0x12340002 || event) {
        fprintf(stderr,"unexpected stop %lx, pc %x, event %x\n",s,pc,event);
        _exit(4);
    }
    return NULL;
}
static void prepare(Worker *w,int index,const unsigned char *code,size_t size) {
    char name[80];
    snprintf(name,sizeof name,"/spu/cell-ai-%ld-%d",(long)getpid(),index);
    w->fd=syscall(SYS_spu_create,name,0,0700,-1);
    if (w->fd<0) fail("spu_create");
    int mem=channel(w->fd,"mem",O_RDWR);
    unsigned char check[4096];
    REQUIRE(size && size<=sizeof check && !(size%4));
    if (pwrite(mem,code,size,0)!=(ssize_t)size ||
        pread(mem,check,size,0)!=(ssize_t)size) fail("local store");
    REQUIRE(!memcmp(code,check,size));
    REQUIRE(!close(mem));
    w->tx=channel(w->fd,"wbox",O_WRONLY);
    w->rx=channel(w->fd,"ibox",O_RDONLY);
    w->data=&blocks[index];
}
static unsigned physical(Worker *w) {
    int fd=channel(w->fd,"phys-id",O_RDONLY);
    char str[32]={0}, *end;
    if (read(fd,str,sizeof(str)-1)<=0) fail("phys-id");
    REQUIRE(!close(fd));
    unsigned long id=strtoul(str,&end,0);
    REQUIRE(end!=str && (*end=='\n' || !*end) && id<MAX_SPU);
    return (unsigned)id;
}
typedef struct { uint64_t setup, ready, echo; unsigned mask; } Startup;
static Startup start_program(Worker *team,int n,int rep,const unsigned char *code,size_t size) {
    unsigned mask=0;
    REQUIRE(n>=1 && n<=MAX_SPU);
    uint64_t t0=now();
    for (int i=0;i<n;i++) prepare(team+i,i,code,size);
    uint64_t t1=now();
    for (int i=0;i<n;i++) REQUIRE(!pthread_create(&team[i].tid,NULL,run,team+i));
    for (int i=0;i<n;i++) expect(team+i,0x4345);
    uint64_t t2=now();
    for (int i=0;i<n;i++) {
        unsigned bit=1u<<physical(team+i);
        REQUIRE(!(mask&bit));
        mask|=bit;
    }
    uint64_t t3=now();
    int rounds=ECHO;
#ifdef SPU_SCHEDULE
    if (code==quick_image) rounds=1;
#endif
    for (int r=0;r<rounds;r++) {
        uint32_t q=(rep<<24)|(n<<16)|(r<<8);
        for (int i=0;i<n;i++) send_word(team+i,q+i);
        for (int i=0;i<n;i++) expect(team+i,q+i+1);
    }
    return (Startup){t1-t0,t2-t1,now()-t3,mask};
}
static Startup start_workers(Worker *team,int n,int rep) {
    return start_program(team,n,rep,image,sizeof image);
}
static void stop_workers(Worker *team,int n) {
    for (int i=0;i<n;i++) send_word(team+i,0);
    for (int i=0;i<n;i++) {
        Worker *w=team+i;
        REQUIRE(!pthread_join(w->tid,NULL));
        REQUIRE(!close(w->tx) && !close(w->rx) && !close(w->fd));
    }
}
