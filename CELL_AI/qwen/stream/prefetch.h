/* Q07-05. Bound explicit page touches by the next tensor, zone and budget.
 * A partial first page is shared with the tensor already being consumed. */
enum { PAGE_BYTES=4096, ALL_PAGES=-1 };
static int page_limit=ALL_PAGES,probe;
struct TouchStats { unsigned jobs,pages,peak; };
static struct TouchStats touched;

static unsigned touch_count(unsigned start,unsigned end,int cap) {
    unsigned first=(start+PAGE_BYTES-1)/PAGE_BYTES;
    unsigned last=(end+PAGE_BYTES-1)/PAGE_BYTES;
    unsigned n=first>=last?0:last-first;
    return cap>=0 && n>(unsigned)cap?(unsigned)cap:n;
}

static int parse_pages(const char *arg) {
    if (!strcmp(arg,"all")) return ALL_PAGES;
    if (!strcmp(arg,"0")) return 0;
    if (!strcmp(arg,"128")) return 128;
    if (!strcmp(arg,"256")) return 256;
    if (!strcmp(arg,"384")) return 384;
    return -2;
}

static void warm_pages(unsigned start,unsigned end) {
    unsigned n=touch_count(start,end,page_limit);
    if (!n) return;
    unsigned first=(start+PAGE_BYTES-1)&~(PAGE_BYTES-1u);
    const volatile unsigned char *p=arena;
    for (unsigned j=0;j<n;j++) (void)p[first+PAGE_BYTES*j];
    touched.jobs++;
    touched.pages+=n;
    if (touched.peak<n) touched.peak=n;
}
