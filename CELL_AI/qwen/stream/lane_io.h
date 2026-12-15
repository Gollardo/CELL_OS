/* Wire order per request: lane count, then length, limit, token IDs for
 * each lane. Ranking adds a selection flag and a counted list after each
 * input. Only the client formats this input. Validate on both ends. */
static int read_batch(struct Batch *b) {
    int scan=scanf("%d",&b->count);
    if (scan==EOF) return 0;
    CHECK(scan==1 && b->count>=1 && b->count<=LANES);
#ifdef CELL_RANK
    ranking.lanes=b->count;
    CHECK(scanf("%d",&ranking.selected)==1 && (ranking.selected==0 || ranking.selected==1));
#endif
    for (int i=0;i<b->count;i++) {
        struct Sequence *s=b->seq+i;
        CHECK(scanf("%d%d",&s->length,&s->limit)==2);
        CHECK(s->length>=1 && s->length<=PROMPT);
        for (int p=0;p<s->length;p++) CHECK(scanf("%d",s->input+p)==1);
#ifdef CELL_RANK
        struct CandidateList *c=ranking.list+i;
        CHECK(s->limit==1 && scanf("%d",&c->count)==1 && c->count>=2 && c->count<=RANK_MAX);
        for (int j=0;j<c->count;j++) CHECK(scanf("%d",c->ids+j)==1);
#endif
    }
    CHECK(plan_batch(b));
#ifdef CELL_RANK
    CHECK(rank_plan(&ranking));
#endif
    return 1;
}

static void print_array(const char *key,const int *values,int n) {
    printf("\"%s\":[",key);
    for (int i=0;i<n;i++) printf("%s%d",i?",":"",values[i]);
    printf("],");
}

static void print_batch(const struct Batch *b,const struct Frame *f,const int *ids) {
    int lengths[LANES],limits[LANES];
    for (int i=0;i<b->count;i++) {
        lengths[i]=b->seq[i].length;
        limits[i]=b->seq[i].limit;
    }
    printf("\"positions\":%d,",f->rows);
    print_array("lengths",lengths,b->count);
    print_array("limits",limits,b->count);
    print_array("lanes",f->lane,f->active);
    print_array("ids",ids,f->active);
#ifdef CELL_RANK
    int counts[LANES],ties[LANES],words[RANK_ROWS],n=0;
    uint32_t bits[RANK_ROWS];
    for (int a=0;a<f->active;a++) {
        const struct CandidateList *s=ranking.list+a;
        counts[a]=s->count;
        ties[a]=s->tie;
        for (int j=0;j<s->count;j++) {
            CHECK(n<RANK_ROWS);
            words[n]=s->ids[j];
            memcpy(&bits[n],&s->scores[j],sizeof(uint32_t));
            n++;
        }
    }
    printf("\"selected\":%d,\"unique_rows\":%d,\"copied_rows\":%d,",ranking.selected,ranking.count,
           ranking.selected?ranking.copied:V);
    print_array("counts",counts,f->active);
    print_array("ties",ties,f->active);
    print_array("full_ids",ranking.full_ids,f->active);
    print_array("candidate_ids",words,n);
    printf("\"score_bits\":[");
    for (int j=0;j<n;j++) printf("%s%u",j?",":"",(unsigned)bits[j]);
    printf("],");
#endif
}

static void dump_frame(FILE *out,FILE *states,const struct Frame *f) {
    for (int a=0;a<f->active;a++) {
#ifdef CELL_RANK
        (void)out;
#else
        dump(out,lane_logits[a],V);
#endif
        dump(states,&lane_state[a][0][0],L*D);
    }
}
