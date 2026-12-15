/* Q08-01. Read-only Linux ps3vram block cache counters. Both are system
 * totals, not hardware performance counters or per-process DMA bytes. */
struct RsxCounters { uint32_t hits,misses; };

static int rsx_value(const char **cursor,const char *label,uint32_t *out) {
    const char *s=*cursor;
    size_t n=strlen(label);
    if (strncmp(s,label,n) || s[n]<'0' || s[n]>'9') return 0;
    s+=n;
    uint32_t v=0;
    while (*s>='0' && *s<='9') {
        unsigned digit=(unsigned)(*s++-'0');
        if (v>(UINT32_MAX-digit)/10) return 0;
        v=v*10+digit;
    }
    if (*s!='\n') return 0;
    *cursor=s+1;
    *out=v;
    return 1;
}

static int rsx_parse(const char *s,struct RsxCounters *c) {
    return rsx_value(&s,"hit:",&c->hits) && rsx_value(&s,"miss:",&c->misses) && !*s;
}

static struct RsxCounters rsx_sample(void) {
    char text[96];
    int file=open("/proc/ps3vram",O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
    CHECK(file>=0);
    size_t n=0;
    for (;;) {
        CHECK(n<sizeof text-1);
        ssize_t got=read(file,text+n,sizeof text-1-n);
        if (got<0 && errno==EINTR) continue;
        CHECK(got>=0);
        if (!got) break;
        n+=(size_t)got;
    }
    CHECK(close(file)==0 && !memchr(text,0,n));
    text[n]=0;
    struct RsxCounters sample={0};
    CHECK(rsx_parse(text,&sample));
    return sample;
}

static struct RsxCounters rsx_difference(struct RsxCounters a,struct RsxCounters b) {
    /* The driver exports unsigned 32-bit values. Bound deltas separately
     * during analysis to catch discontinuities, including module resets. */
    return (struct RsxCounters){b.hits-a.hits,b.misses-a.misses};
}

static void rsx_print(struct RsxCounters start,struct RsxCounters end,double cost) {
    struct RsxCounters delta=rsx_difference(start,end);
    printf("\"rsx_hits\":%u,\"rsx_misses\":%u,\"rsx_sample_s\":%.9f,",
           (unsigned)delta.hits,(unsigned)delta.misses,cost);
}
