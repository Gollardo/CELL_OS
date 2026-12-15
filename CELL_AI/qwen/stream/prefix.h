/* Q07-16. Single active stream. KV slots [0,n) are untouched by decode
 * and remain valid for the exact shared prefix of the next prompt. Never
 * skip the last position, even for an identical or shorter request. */
struct Prefix {
    int length,ids[PROMPT];
};

static int start_prefix(struct Prefix *cache,const int *input,int n,int reset) {
    CHECK(n>0 && n<=PROMPT && (reset==0 || reset==1));
    int same=0;
    if (!reset) {
        while (same<cache->length && same+1<n && cache->ids[same]==input[same])
            same++;
    }
    memcpy(cache->ids,input,(size_t)n*sizeof *input);
    cache->length=n;
    return same;
}
