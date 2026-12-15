/* PPE scheduling only. 0 keeps the pipeline layout, 1 splits the final
 * partial wave. Larger values specify the exact number of full waves. */
enum { ORIGINAL=0, TAIL=1, TEAM=6, SCALE=255 };
_Static_assert(TILES_TOTAL==4000 && STREAM_WIDTH==64,"schedule geometry");

static int scheduled(Worker *workers,int n,const float *x,float *dst,int policy,int *counts) {
    if (policy==SCALE) REQUIRE(n>=2 && n<=TEAM);
    if ((n!=TEAM && policy!=SCALE) || policy==ORIGINAL) {
        int sent=project_stream(workers,n,x,dst);
        if (counts) {
            for (int base=0;base<TILES_TOTAL;base+=STREAM_WIDTH) {
                int left=TILES_TOTAL-base;
                counts[(base/STREAM_WIDTH)%n]+=left<STREAM_WIDTH?left:STREAM_WIDTH;
            }
        }
        return sent;
    }
    REQUIRE(policy==TAIL || policy==11 || policy==6 || policy==3 || policy==SCALE);
    int waves=policy==TAIL?(TILES_TOTAL+TEAM*STREAM_WIDTH-1)/(TEAM*STREAM_WIDTH):policy;
    if (policy==SCALE) waves=(TILES_TOTAL+255*n-1)/(255*n);
    int total=n*waves;
    int offset=0;
    memcpy(input,x,sizeof input);
    __sync_synchronize();
    for (int wave=0;wave<waves;wave++) {
        for (int i=0;i<n;i++) {
            int len;
            if (policy==TAIL) {
                const int rest=TILES_TOTAL%(TEAM*STREAM_WIDTH);
                len=wave+1<waves?STREAM_WIDTH:rest/TEAM+(i<rest%TEAM);
            } else {
                int order=wave*n+i;
                len=TILES_TOTAL/total+(order<TILES_TOTAL%total);
            }
            REQUIRE(offset>=0 && offset<32768 && len>0 && len<=255 && offset+len<=TILES_TOTAL);
            send_word(workers+i,((unsigned)offset<<8)|len);
            if (counts) counts[i]+=len;
            offset+=len;
        }
        for (int i=0;i<n;i++) expect(workers+i,1);
    }
    __sync_synchronize();
    REQUIRE(offset==TILES_TOTAL);
    for (int i=0;i<VOCAB;i++) dst[i]=output.logits[i][0];
    return total;
}
