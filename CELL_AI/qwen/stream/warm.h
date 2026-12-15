/* Q07-12. The reader is the sole writer until it posts the final completion.
 * All paths cover exactly one MiB per credit. Advice is only applied to
 * the immutable prefix of the caller's own anonymous mapping. */
enum { USER_TOUCH, WILL, POPULATE, WILL_POPULATE, WILL_TOUCH };
static int warm_mode;
struct WarmStats {
    unsigned will,populate;
    double cpu;
    long major,minor,voluntary,involuntary;
#ifdef CELL_METER
    long blocks;
#endif
};
static struct WarmStats warmed;

static int parse_warm(const char *arg) {
    if (!strcmp(arg,"touch")) return USER_TOUCH;
    if (!strcmp(arg,"will")) return WILL;
    if (!strcmp(arg,"populate")) return POPULATE;
    if (!strcmp(arg,"will-populate")) return WILL_POPULATE;
    if (!strcmp(arg,"will-touch")) return WILL_TOUCH;
    return -1;
}

static double usage_time(const struct rusage *u) {
    return u->ru_utime.tv_sec+u->ru_stime.tv_sec+
        (u->ru_utime.tv_usec+u->ru_stime.tv_usec)*1e-6;
}

static void warm_done(const struct rusage *start) {
    struct rusage now;
    CHECK(!getrusage(RUSAGE_THREAD,&now));
    warmed.cpu=usage_time(&now)-usage_time(start);
#ifdef CELL_METER
    warmed.blocks=now.ru_inblock-start->ru_inblock;
    CHECK(warmed.blocks>=0);
#endif
    warmed.major=now.ru_majflt-start->ru_majflt;
    warmed.minor=now.ru_minflt-start->ru_minflt;
    warmed.voluntary=now.ru_nvcsw-start->ru_nvcsw;
    warmed.involuntary=now.ru_nivcsw-start->ru_nivcsw;
}

static void warm_chunk(unsigned i) {
    CHECK(i<LEAD_MIB && arena && (i+1)*MIB<=paged);
    unsigned char *p=arena+i*MIB;
    if (warm_mode==WILL || warm_mode==WILL_POPULATE || warm_mode==WILL_TOUCH) {
        CHECK(!madvise(p,MIB,MADV_WILLNEED));
        warmed.will++;
    }
    if (warm_mode==POPULATE || warm_mode==WILL_POPULATE) {
        CHECK(!madvise(p,MIB,MADV_POPULATE_READ));
        warmed.populate++;
    }
    if (warm_mode==USER_TOUCH || warm_mode==WILL_TOUCH)
        warm_pages(i*MIB,(i+1)*MIB);
    else
        touched.jobs++;
}

static void check_warm(void) {
    unsigned user=(warm_mode==USER_TOUCH || warm_mode==WILL_TOUCH);
    unsigned will=(warm_mode==WILL || warm_mode==WILL_POPULATE || warm_mode==WILL_TOUCH);
    unsigned populate=(warm_mode==POPULATE || warm_mode==WILL_POPULATE);
    CHECK(lead_mib==6 && warm_mode>=USER_TOUCH && warm_mode<=WILL_TOUCH);
    CHECK(touched.jobs==LEAD_MIB && touched.pages==user*(paged/PAGE_BYTES));
    CHECK(warmed.will==will*LEAD_MIB && warmed.populate==populate*LEAD_MIB);
}
