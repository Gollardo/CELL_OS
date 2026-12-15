#include "engine.h"
static float next_value(uint32_t *state) {
    *state=*state*1664525u+1013904223u;
    return (float)((int)((*state>>24)%15)-7);
}
/* All terms and partial sums fit exactly in FP32, even with SIMD reduction. */
static void fill(Block *b,uint32_t seed,float expected[ROWS]) {
    for (int j=0;j<WIDTH;j++) b->x[j]=next_value(&seed);
    for (int i=0;i<ROWS;i++) {
        float total=0;
        for (int j=0;j<WIDTH;j++) {
            b->w[i][j]=next_value(&seed);
            total+=b->x[j]*b->w[i][j];
        }
        expected[i]=total;
    }
    memset(b->guard1,0xa5,sizeof b->guard1);
    memset(b->guard2,0xa5,sizeof b->guard2);
    memset(b->y,0xff,sizeof b->y);
}
static void check(Block *b,const float expected[ROWS]) {
    for (int i=0;i<32;i++)
        REQUIRE(b->guard1[i]==0xa5a5a5a5u && b->guard2[i]==0xa5a5a5a5u);
    for (int i=0;i<ROWS;i++)
        for (int k=0;k<4;k++) REQUIRE(b->y[i][k]==expected[i]);
}
static uint64_t gemv(Worker *team,int n,int count,int seed) {
    float expected[MAX_SPU][ROWS];
    for (int i=0;i<n;i++) fill(team[i].data,seed+i,expected[i]);
    __sync_synchronize();
    uint64_t start=now();
    for (int i=0;i<n;i++) send_word(team+i,count);
    for (int i=0;i<n;i++) expect(team+i,1);
    __sync_synchronize();
    uint64_t elapsed=now()-start;
    for (int i=0;i<n;i++) check(team[i].data,expected[i]);
    return elapsed;
}
static void sample(int n,int rep,int dma) {
    Worker team[MAX_SPU];
    Startup s=start_workers(team,n,rep);
    uint64_t single=0,batch=0;
    if (dma) {
        for (int i=0;i<n;i++) {
            send_word(team+i,1);
            send_address(team+i,team[i].data);
            send_address(team+i,team[i].data->y);
        }
        int seed=(rep*10+n)*100;
        single=gemv(team,n,1,seed);
        batch=gemv(team,n,BATCH,seed+20);
    }
    uint64_t t5=now();
    stop_workers(team,n);
    uint64_t t6=now();
    struct rusage ru;
    REQUIRE(!getrusage(RUSAGE_SELF,&ru));
    printf("{\"n\":%d,\"round\":%d,\"mask\":%u,\"echoes\":%d,\"batch\":%d,"
           "\"setup_ns\":%llu,\"ready_ns\":%llu,\"echo_ns\":%llu,"
           "\"single_ns\":%llu,\"batch_ns\":%llu,\"close_ns\":%llu,\"peak_kib\":%ld}\n",
           n,rep,s.mask,ECHO,dma?BATCH:0,(unsigned long long)s.setup,
           (unsigned long long)s.ready,(unsigned long long)s.echo,
           (unsigned long long)single,(unsigned long long)batch,(unsigned long long)(t6-t5),
           ru.ru_maxrss);
    fflush(stdout);
}
int main(int argc,char **argv) {
    if (argc!=3 || (strcmp(argv[1],"mail") && strcmp(argv[1],"dma")) ||
        (strcmp(argv[2],"single") && strcmp(argv[2],"all"))) return 1;
    int limit=!strcmp(argv[2],"single")?1:MAX_SPU;
    alarm(40);
    for (int r=0;r<5;r++) for (int j=0;j<limit;j++)
        sample(1+(j+r)%limit,1+r,!strcmp(argv[1],"dma"));
    return 0;
}
