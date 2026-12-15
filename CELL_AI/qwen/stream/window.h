/* Q07-04. Repeat one decode position after a single real prefill.
 * Window changes only happen with the helper idle and outside model timing. */
static int replay;
#ifdef CELL_SCAN
/* Q07-10. Five rotations of the same cap sequence. Each cap appears once
 * in every ordinal position and once per round. The reader is idle on entry. */
#ifdef CELL_RECYCLE
/* The five thresholds are defined in recycle.h. */
#elif defined(CELL_WARM)
static const int budgets[]={USER_TOUCH,WILL,POPULATE,WILL_POPULATE,WILL_TOUCH};
#elif defined(CELL_LEAD)
static const int budgets[]={0,4,6,8,12};
#else
static const int budgets[]={0,128,256,384,ALL_PAGES};
#endif
enum { REPLAY_STEPS=26 };
#else
static const unsigned plans[][4]={
    {0,1,3,2}, {1,2,0,3}, {2,3,1,0}, {3,0,2,1}, {0,2,1,3}
};
enum { REPLAY_STEPS=1+sizeof(plans)/sizeof(plans[0][0]) };

#endif

static void select_window(const char *arg) {
#ifdef CELL_LEAD
    page_limit=ALL_PAGES;
    ahead=1;
#ifdef CELL_WARM
    lead_mib=6;
#ifdef CELL_RECYCLE
    if (!strncmp(arg,"recycle-",8)) {
        recycle_choice=parse_recycle(arg+8);
        CHECK(recycle_choice>0);
#else
    if (!strncmp(arg,"warm-",5)) {
        warm_mode=parse_warm(arg+5);
        CHECK(warm_mode>=0);
#endif
#else
    if (!strncmp(arg,"lead-",5)) {
        lead_mib=parse_lead(arg+5);
        CHECK(lead_mib>0);
#endif
    } else {
        CHECK(!strcmp(arg,"replay"));
        replay=1;
    }
#else
    if (!strncmp(arg,"pages-",6) || !strncmp(arg,"probe-",6)) {
        probe=!strncmp(arg,"probe-",6);
        page_limit=parse_pages(arg+6);
        CHECK(page_limit>=ALL_PAGES && paged==192*MIB);
        ahead=page_limit!=0;
    } else if (!strcmp(arg,"replay")) replay=1;
    else if (!strcmp(arg,"176")) paged=176*MIB;
    else if (!strcmp(arg,"184") || !strcmp(arg,"184-next")) {
        paged=184*MIB;
        ahead=!strcmp(arg,"184-next");
    } else CHECK(!strcmp(arg,"192"));
#endif
}

static void prepare_step(int i) {
    CHECK(!in_flight);
#ifdef CELL_RECYCLE
    warm_mode=i?POPULATE:USER_TOUCH;
    recycle_start(i?recycle_choice:2);
#endif
    if (probe || !replay || !i) return;
    CHECK(i<REPLAY_STEPS);
#ifdef CELL_SCAN
    CHECK(paged==192*MIB && recycled==paged);
    int round=(i-1)/5,slot=(i-1)%5;
#ifdef CELL_RECYCLE
    recycle_start(recycle_sizes[(2*round+slot)%5]);
#elif defined(CELL_WARM)
    warm_mode=budgets[(2*round+slot)%5];
#elif defined(CELL_LEAD)
    lead_mib=budgets[(2*round+slot)%5];
#else
    page_limit=budgets[(2*round+slot)%5];
    ahead=page_limit!=0;
#endif
#else
    unsigned mode=plans[(i-1)/4][(i-1)%4];
    unsigned target=(mode==0?192:mode==2?176:184)*MIB;
    unsigned previous=paged;
    CHECK(recycled==previous);
    ahead=mode==3;
    paged=target;
    if (previous<target) {
        while (recycled<target) pageout(recycled+4*MIB);
    } else {
        for (unsigned j=target;j<previous;j+=4*MIB) {
            touch_pages(j,j+4*MIB);
            require_guard();
        }
    }
#endif
}
/* The trace spool is tmpfs. Store the prefill and first decode only, and
 * byte-compare all remaining replays before accepting their measurements. */
static void replay_check(int i) {
    static float reference[V],layers[L][D];
    if (i==1) {
        memcpy(reference,logits,sizeof reference);
        memcpy(layers,layer_end,sizeof layers);
    } else if (i>1) {
        CHECK(!memcmp(reference,logits,sizeof reference));
        CHECK(!memcmp(layers,layer_end,sizeof layers));
    }
}
