/* Outputs use the original active order, with no gaps for completed
 * streams. Their positions in the batch are carried in Frame.lane. */
static float frame_keys[ROW_CAP][K] ALIGNED,frame_values[ROW_CAP][K] ALIGNED;
static float lane_logits[LANES][V] ALIGNED,lane_state[LANES][L][D] ALIGNED;
static float head_tile[LANES*CHUNK] ALIGNED;

static void scatter_kv(const struct Frame *f,int layer) {
    for (int p=0;p<f->rows;p++) {
        int base=f->offset[p],pos=f->position[p],slot=base+pos;
        CHECK(pos>=0 && pos<CTX && base>=0 && slot<KV_CAP);
        memcpy(keys[layer][slot],frame_keys[p],K*sizeof(float));
        memcpy(values[layer][slot],frame_values[p],K*sizeof(float));
        attention(keys[layer]+base,values[layer]+base,p,pos);
    }
}

static void score_lanes(int active,int offset,int size) {
    CHECK(active>=1 && active<=LANES && size>0 && size<=CHUNK && offset+size<=V);
    quad_matmul(head_tile,&z[0][0],D,size,active);
    for (int a=0;a<active;a++)
        memcpy(lane_logits[a]+offset,head_tile+(size_t)a*size,(size_t)size*sizeof(float));
}

#ifdef CELL_RANK
static void rank_finish(const struct Frame *f,struct Ranking *r,int *ids) {
    int active=f->active;
    CHECK(active==r->lanes && r->copied==(r->selected?r->count:0));
    if (r->selected) {
        double t=tick();
        quad_matmul(head_tile,&z[0][0],D,RANK_ROWS,active);
        head+=tick()-t;
        for (int a=0;a<active;a++)
            for (int j=r->count;j<RANK_ROWS;j++) CHECK(head_tile[a*RANK_ROWS+j]==0.f);
    }
    for (int a=0;a<active;a++) {
        CHECK(f->lane[a]==a);
        struct CandidateList *s=r->list+a;
        r->full_ids[a]=r->selected?-1:argmax(lane_logits[a]);
        for (int j=0;j<s->count;j++) {
            int slot=s->slots[j];
            CHECK(slot>=0 && slot<r->count && r->sorted[slot]==s->ids[j]);
            s->scores[j]=r->selected?head_tile[a*RANK_ROWS+slot]:lane_logits[a][s->ids[j]];
        }
        ids[a]=rank_best(s);
    }
}
#endif
