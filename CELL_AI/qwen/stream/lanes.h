/* Q07-15. An active lane is one independent greedy stream. Physical rows
 * are compacted on every forward pass. KV addresses never move within a
 * batch and each RoPE position is relative to its own prompt. */
enum { LANES=4, ROW_CAP=128, KV_CAP=ROW_CAP+LANES*NEW };
struct Sequence {
    int length,limit,input[PROMPT],offset,last,ended;
};
struct Batch {
    struct Sequence seq[LANES];
    int count,rows,budget;
};
struct Frame {
    int active,rows;
    int lane[LANES],last[LANES];
    int input[ROW_CAP],offset[ROW_CAP],position[ROW_CAP];
};

static int stop_token(int id) {
    return id==151645 || id==151643;
}

static int plan_batch(struct Batch *b) {
    if (b->count<1 || b->count>LANES) return 0;
    b->rows=b->budget=0;
    for (int i=0;i<b->count;i++) {
        struct Sequence *s=b->seq+i;
        if (s->length<1 || s->length>PROMPT || s->limit<1 || s->limit>NEW) return 0;
        for (int p=0;p<s->length;p++) if (s->input[p]<0 || s->input[p]>=V) return 0;
        s->offset=b->rows+b->budget;
        s->last=-1;
        s->ended=0;
        b->rows+=s->length;
        b->budget+=s->limit;
        if (b->rows>ROW_CAP || b->rows+b->budget>KV_CAP) return 0;
    }
    return 1;
}

static int make_frame(struct Frame *f,const struct Batch *b,int step) {
    CHECK(step>=0 && step<=NEW);
    f->active=f->rows=0;
    for (int i=0;i<b->count;i++) {
        const struct Sequence *s=b->seq+i;
        if (s->ended || step>=s->limit) continue;
        int n=step?1:s->length;
        int base=step?s->length+step-1:0;
        CHECK(f->rows+n<=ROW_CAP && base+n<=s->length+s->limit && base+n<=CTX);
        for (int p=0;p<n;p++) {
            int r=f->rows++;
            f->input[r]=step?s->last:s->input[p];
            f->offset[r]=s->offset;
            f->position[r]=base+p;
            CHECK(s->offset+base+p<KV_CAP && f->input[r]>=0 && f->input[r]<V);
        }
        f->lane[f->active]=i;
        f->last[f->active++]=f->rows-1;
    }
    return f->active;
}

static void accept_frame(struct Batch *b,const struct Frame *f,const int *result) {
    for (int a=0;a<f->active;a++) {
        struct Sequence *s=b->seq+f->lane[a];
        CHECK(!s->ended && result[a]>=0 && result[a]<V);
        s->last=result[a];
        s->ended=stop_token(result[a]);
    }
}
