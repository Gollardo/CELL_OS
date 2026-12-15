/* Q07-17. One bounded list per sequence. Sort a copy of the union for
 * reading the original embedding chunks. Preserve the submitted order
 * independently so ties and the reported scores are unambiguous. */
enum { RANK_MAX=32, RANK_ROWS=K, CODE_BYTES=D/2, SCALE_BYTES=D/32 };
_Static_assert(RANK_ROWS==LANES*RANK_MAX && RANK_ROWS==128 && D==896,"rank tile geometry");

struct CandidateList {
    int count,ids[RANK_MAX],slots[RANK_MAX],tie;
    float scores[RANK_MAX];
};
struct Ranking {
    int selected,lanes,count,copied;
    int sorted[RANK_ROWS],full_ids[LANES];
    struct CandidateList list[LANES];
};

static int rank_plan(struct Ranking *r) {
    if ((r->selected!=0 && r->selected!=1) || r->lanes<1 || r->lanes>LANES) return 0;
    r->count=r->copied=0;
    for (int a=0;a<r->lanes;a++) {
        struct CandidateList *s=r->list+a;
        if (s->count<2 || s->count>RANK_MAX) return 0;
        for (int j=0;j<s->count;j++) {
            int id=s->ids[j];
            if (id<0 || id>=151643 || id>=V) return 0;
            for (int k=0;k<j;k++) if (s->ids[k]==id) return 0;
            int k=0;
            while (k<r->count && r->sorted[k]<id) k++;
            if (k<r->count && r->sorted[k]==id) continue;
            if (r->count>=RANK_ROWS) return 0;
            memmove(&r->sorted[k+1],&r->sorted[k],(size_t)(r->count-k)*sizeof(int));
            r->sorted[k]=id;
            r->count++;
        }
    }
    for (int a=0;a<r->lanes;a++) {
        struct CandidateList *s=r->list+a;
        for (int j=0;j<s->count;j++) {
            int k=0;
            while (k<r->count && r->sorted[k]!=s->ids[j]) k++;
            if (k==r->count) return 0;
            s->slots[j]=k;
        }
    }
    return 1;
}

static void rank_begin(const struct Ranking *r,unsigned char *dst) {
    CHECK(r->selected && !r->copied && r->count>=2 && r->count<=RANK_ROWS);
    /* Unused rows have zero scale. All four outputs stay finite and the
     * existing 128-row K projection kernel needs no new DMA commands. */
    memset(dst,0,RANK_ROWS*(CODE_BYTES+SCALE_BYTES));
}

static void rank_copy(struct Ranking *r,unsigned char *dst,const unsigned char *src,
                      int first,int rows) {
    CHECK(r->selected && first>=0 && first<V && !(first%CHUNK));
    CHECK(rows==(V-first<CHUNK?V-first:CHUNK));
    int begin=r->copied;
    while (r->copied<r->count && r->sorted[r->copied]<first+rows) {
        int i=r->copied++,j=r->sorted[i]-first;
        CHECK(i>=0 && i<RANK_ROWS && j>=0 && j<rows);
        memcpy(dst+i*CODE_BYTES,src+j*CODE_BYTES,CODE_BYTES);
    }
    /* Separate scale plane after the compressed codes in each chunk. */
    for (int i=begin;i<r->copied;i++) {
        int j=r->sorted[i]-first;
        memcpy(dst+RANK_ROWS*CODE_BYTES+i*SCALE_BYTES,
               src+rows*CODE_BYTES+j*SCALE_BYTES,SCALE_BYTES);
    }
}

static int rank_best(struct CandidateList *s) {
    CHECK(s->count>=2 && s->count<=RANK_MAX);
    int best=0;
    s->tie=0;
    for (int i=0;i<s->count;i++) {
        CHECK(isfinite(s->scores[i]));
        if (s->scores[i]>s->scores[best]) { best=i; s->tie=0; }
        else if (i && s->scores[i]==s->scores[best]) {
            s->tie=1;
            if (s->ids[i]<s->ids[best]) best=i;
        }
    }
    /* The wire requires a valid ID. The client exposes a tie as no answer. */
    return s->ids[best];
}
