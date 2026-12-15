/* Run the real PPE dispatch loops against synthetic mailboxes. No PS3 needed. */
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define REQUIRE assert
#define SPU_GENERATION
#define SPU_PHASE 8
#define SPU_SCHEDULE 0
enum { WIDTH=288,VOCAB=32000,TILES_TOTAL=4000 };
typedef struct { int id; } Worker;
typedef struct { unsigned mask; } Startup;
typedef struct {
    struct { float *wcls; } weights;
    float *data;
    int file_size;
} Transformer;
static const unsigned char pipeline_image[496], quick_image[496], mapped_image[384];
static Startup start_program(Worker *w,int n,int r,const unsigned char *p,size_t s) {
    (void)w; (void)r; (void)p; (void)s;
    return (Startup){(1u<<n)-1};
}
static void send_address(Worker *w,void *ptr) { (void)w; (void)ptr; }
static int assigned[6],next,waiting,replies,rounds,sent;
static void send_word(Worker *w,uint32_t v) {
    int start=v>>8, len=v&255;
    assert(!replies && waiting==w->id && len && start==next && start+len<=TILES_TOTAL);
    assigned[w->id]+=len;
    next+=len;
    waiting++;
    sent++;
}
static void expect(Worker *w,uint32_t value) {
    assert(value==1 && waiting>replies && replies==w->id);
    if (++replies==waiting) {
        rounds++;
        replies=waiting=0;
    }
}
#include "../experiments/spu/direct.h"

int main(void) {
    float x[WIDTH]={0},dst[VOCAB];
    Worker workers[6]={{0},{1},{2},{3},{4},{5}};
    int policies[]={ORIGINAL,TAIL,11,6,3,SCALE};
    int old[]={704,704,672,640,640,640};
    for (int n=1;n<=6;n++) {
        for (int p=0;p<(n==1?5:6);p++) {
            int histogram[6]={0};
            int split=(n==6 && p!=0) || policies[p]==SCALE;
            int waves=p==1?11:policies[p];
            if (policies[p]==SCALE) waves=(TILES_TOTAL+255*n-1)/(255*n);
            for (int record=0;record<=1;record++) {
                memset(assigned,0,sizeof assigned);
                next=sent=rounds=waiting=replies=0;
                int total=scheduled(workers,n,x,dst,policies[p],record?histogram:NULL);
                assert(!waiting && !replies && next==TILES_TOTAL && sent==total);
                assert(total==(split?n*waves:63));
                assert(rounds==(split?waves:(63+n-1)/n));
                for (int i=0;i<6;i++) {
                    if (record) assert(histogram[i]==assigned[i]);
                    if (n==6) assert(assigned[i]==(split?666+(i<4):old[i]));
                    if (policies[p]==SCALE && i<n)
                        assert(assigned[i]==TILES_TOTAL/n+(i<TILES_TOTAL%n));
                    if (i>=n) assert(!assigned[i]);
                }
            }
        }
    }
    return 0;
}
