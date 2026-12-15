/* No model, network or SPU needed. Compare each lane with its own history,
 * including holes after intermediate EOS and batch memory reuse. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define CHECK(x) assert(x)
enum { PROMPT=64, NEW=32, CTX=PROMPT+NEW, V=151936 };
#include "qwen/stream/lanes.h"

static void exercise(struct Batch *b,const int end[LANES]) {
    int sentinel[KV_CAP],emitted[LANES]={0},total=0;
    for (int i=0;i<KV_CAP;i++) sentinel[i]=-1;
    CHECK(plan_batch(b));
    for (int step=0;step<=NEW;step++) {
        struct Frame f;
        int ids[LANES]={0};
        int count=make_frame(&f,b,step),a=0,p=0;
        for (int i=0;i<b->count;i++) {
            struct Sequence *s=b->seq+i;
            if (step>=s->limit || step>end[i]) continue;
            CHECK(a<count && f.lane[a]==i);
            int n=step?1:s->length;
            for (int j=0;j<n;j++,p++) {
                int pos=step?s->length+step-1:j,slot=f.offset[p]+f.position[p];
                CHECK(f.position[p]==pos && f.offset[p]==s->offset);
                CHECK(f.input[p]==(step?i*100+step-1:s->input[j]));
                CHECK(slot>=0 && slot<KV_CAP && sentinel[slot]==-1);
                for (int t=0;t<pos;t++) CHECK(sentinel[s->offset+t]==i);
                sentinel[slot]=i;
            }
            CHECK(f.last[a]==p-1);
            ids[a++]=step==end[i]?(i%2?151643:151645):i*100+step;
            emitted[i]++;
            total++;
        }
        CHECK(a==count && p==f.rows && count<=LANES && p<=ROW_CAP);
        if (!count) break;
        accept_frame(b,&f,ids);
    }
    for (int i=0;i<b->count;i++)
        CHECK(emitted[i]==(b->seq[i].limit<end[i]+1?b->seq[i].limit:end[i]+1));
    CHECK(total<=b->budget);
}

int main(void) {
    struct Batch b={0};
    CHECK(!plan_batch(&b));
    b.count=5;
    CHECK(!plan_batch(&b));
    b.count=4;
    int end[LANES]={32,32,32,32};
    for (int i=0;i<LANES;i++) {
        b.seq[i].length=32;
        b.seq[i].limit=32;
        for (int j=0;j<PROMPT;j++) b.seq[i].input[j]=i*PROMPT+j;
    }
    exercise(&b,end);
    CHECK(b.rows==ROW_CAP && b.rows+b.budget==KV_CAP);
    b.seq[3].length=33;
    CHECK(!plan_batch(&b));
    b.seq[3].length=0;
    CHECK(!plan_batch(&b));
    b.seq[3].length=1;
    b.seq[3].limit=33;
    CHECK(!plan_batch(&b));
    b.seq[3].limit=1;
    b.seq[3].input[0]=V;
    CHECK(!plan_batch(&b));
    b.seq[3].input[0]=-1;
    CHECK(!plan_batch(&b));
    b.seq[3].input[0]=V-1;
    for (int k=0;k<1024;k++) {
        b.count=1+k%4;
        for (int i=0;i<b.count;i++) {
            b.seq[i].length=1+((k+7*i)%32);
            b.seq[i].limit=1+(k*7+11*i)%32;
            end[i]=(k*5+19*i)%33;
        }
        exercise(&b,end);
    }
    b.count=2;
    b.seq[0].length=b.seq[1].length=64;
    exercise(&b,end);
    puts("KV boundaries, EOS, limits and lane compaction OK");
    return 0;
}
