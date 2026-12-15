/* A02-08. Only the calling PPE thread times completed work. No writes
 * or output until all four windows have been measured. */
#define CELL_WINDOWS
enum stage_id { DENSE, CLASSIFIER, SCORES, SOFTMAX, VALUES, OTHER, STAGE_COUNT };
static struct {
    double elapsed[4][STAGE_COUNT], previous;
    unsigned calls[4][STAGE_COUNT], positions[4], window;
} timing;

static double stamp_window(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) abort();
    return t.tv_sec+t.tv_nsec*1e-9;
}

static void start_window(int pos) {
    if (pos<0 || pos>=256) abort();
    timing.window=pos/64;
    timing.positions[timing.window]++;
    timing.previous=stamp_window();
}

static void stage_tick(enum stage_id id) {
    double end=stamp_window();
    timing.elapsed[timing.window][id]+=end-timing.previous;
    timing.calls[timing.window][id]++;
    timing.previous=end;
}

static void write_windows(FILE *f) {
    const char *names[]={"dense","classifier","scores","softmax","values","other"};
    fprintf(f,",\"windows\":[");
    for (int w=0;w<4;w++) {
        fprintf(f,"%s{\"positions\":%u",w?",":"",timing.positions[w]);
        for (int i=0;i<STAGE_COUNT;i++)
            fprintf(f,",\"%s\":{\"s\":%.9f,\"calls\":%u}",names[i],
                    timing.elapsed[w][i],timing.calls[w][i]);
        fputc('}',f);
    }
    fputc(']',f);
}
