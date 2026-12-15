/* No weights or devices. Prove coverage, slot mapping, exact code and
 * scale placement, padding and ties, including the final short chunk. */
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#define CHECK(x) assert(x)
enum { LANES=4, D=896, K=128, CHUNK=4800, V=151936 };
#include "qwen/stream/rank.h"
static unsigned char raw[CHUNK*(CODE_BYTES+SCALE_BYTES)];
static unsigned char tile[RANK_ROWS*(CODE_BYTES+SCALE_BYTES)+128];

static void verify(struct Ranking *r) {
    CHECK(rank_plan(r));
    for (int k=1;k<r->count;k++) CHECK(r->sorted[k]>r->sorted[k-1]);
    memset(tile,0x55,sizeof tile);
    rank_begin(r,tile);
    for (int start=0;start<V;start+=CHUNK) {
        int n=V-start<CHUNK?V-start:CHUNK;
        for (int i=0;i<n;i++) {
            int id=start+i;
            memset(raw+i*CODE_BYTES,id&255,CODE_BYTES);
            memset(raw+n*CODE_BYTES+i*SCALE_BYTES,(id>>8)&255,SCALE_BYTES);
            raw[i*CODE_BYTES+1]=(unsigned char)(id>>16);
        }
        rank_copy(r,tile,raw,start,n);
    }
    CHECK(r->copied==r->count);
    for (int a=0;a<r->lanes;a++)
        for (int i=0;i<r->list[a].count;i++)
            CHECK(r->sorted[r->list[a].slots[i]]==r->list[a].ids[i]);
    for (int i=0;i<RANK_ROWS;i++) {
        int id=i<r->count?r->sorted[i]:0;
        for (int j=0;j<CODE_BYTES;j++)
            CHECK(tile[i*CODE_BYTES+j]==(j==1?id>>16:id&255));
        for (int j=0;j<SCALE_BYTES;j++)
            CHECK(tile[RANK_ROWS*CODE_BYTES+i*SCALE_BYTES+j]==((id>>8)&255));
    }
    for (size_t j=sizeof tile-128;j<sizeof tile;j++) CHECK(tile[j]==0x55);
}

int main(void) {
    struct Ranking r={.selected=1,.lanes=1};
    struct CandidateList *s=r.list;
    s->count=1;
    CHECK(!rank_plan(&r));
    s->count=2;
    CHECK(!rank_plan(&r));
    for (int k=0;k<4;k++) {
        s->ids[0]=(int[]){-1,V,151643,151661}[k];
        CHECK(!rank_plan(&r));
    }
    s->ids[0]=151642;
    verify(&r);
    r.lanes=4;
    for (int a=0;a<LANES;a++) {
        r.list[a].count=32;
        for (int j=0;j<32;j++) {
            int chunk=31-j;
            r.list[a].ids[j]=chunk*CHUNK+(a==0?0:a==1?1:a==2?100:111);
        }
    }
    verify(&r);
    CHECK(r.count==128);
    for (int a=0;a<LANES;a++) {
        r.list[a].count=4;
        for (int j=0;j<4;j++) r.list[a].ids[j]=(int[]){4799,4800,151642,0}[(j+a)%4];
    }
    verify(&r);
    CHECK(r.count==4);
    s->scores[0]=s->scores[1]=s->scores[2]=s->scores[3]=-1.f;
    CHECK(rank_best(s)==0 && s->tie);
    s->scores[2]=1.f;
    CHECK(rank_best(s)==151642 && !s->tie);
    s->scores[1]=1.f;
    CHECK(rank_best(s)==4800 && s->tie);
    r.selected=3;
    CHECK(!rank_plan(&r));
    r.selected=0;
    r.list[3].count=RANK_MAX+1;
    CHECK(!rank_plan(&r));
    puts("INT4 score tile, short chunk, sort, deduplication, ties and bounds OK");
    return 0;
}
