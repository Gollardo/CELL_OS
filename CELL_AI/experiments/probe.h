/* Included before the pinned forward() in generated, disposable run.c. */
#include <stdint.h>
static double stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec + t.tv_nsec*1e-9;
}
static double stages[12], mark;
static unsigned calls;
static void tick(int i) {
    double end = stamp();
    stages[i] += end - mark;
    mark = end;
}
static void report(void) {
    const char *names[] = {"embed", "norm1", "qkv", "rope", "attention",
        "wo", "residual_norm2", "w1_w3", "swiglu", "w2", "residual_final", "classifier"};
    FILE *f = fopen("profile.json", "w");
    if (!f) abort();
    fprintf(f, "{\"calls\":%u,\"stages_s\":{", calls);
    for (int i=0; i<12; ++i)
        fprintf(f, "%s\"%s\":%.9f", i ? "," : "", names[i], stages[i]);
    fprintf(f, "}}\n");
    if (fclose(f)) abort();
}
static void begin_probe(void) {
    if (!calls && atexit(report)) abort();
    ++calls;
    mark = stamp();
}
