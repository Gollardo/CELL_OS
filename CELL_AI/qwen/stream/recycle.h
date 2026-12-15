/* Q07-13. Vary only the size of MADV_PAGEOUT groups during generation.
 * During the upload and prefill use the original 2 MiB policy. The guard
 * cadence remains at least as frequent as in the original loader. */
static const unsigned recycle_sizes[]={2,3,4,6,10};
static unsigned recycle_choice=2,recycle_mib=2,guard_mark;
static unsigned recycle_calls,recycle_peak,recycle_checks;
static double recycle_guard_time;

static unsigned parse_recycle(const char *arg) {
    if (!strcmp(arg,"2")) return 2;
    if (!strcmp(arg,"3")) return 3;
    if (!strcmp(arg,"4")) return 4;
    if (!strcmp(arg,"6")) return 6;
    if (!strcmp(arg,"10")) return 10;
    return 0;
}

static void recycle_start(unsigned size) {
    CHECK(size>=2 && size<=10);
    recycle_mib=size;
    guard_mark=recycle_calls=recycle_peak=recycle_checks=0;
    recycle_guard_time=0;
}

static void recycle_guard(unsigned end) {
    double start=tick();
    require_guard();
    recycle_guard_time+=tick()-start;
    guard_mark=end;
    recycle_checks++;
}
