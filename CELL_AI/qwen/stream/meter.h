/* Q07-14. Linux task I/O covers all block devices, including swap in
 * ps3vram. This diagnostic never changes the disk admission counters.
 * Sample only on report boundaries, with the prefetcher idle. */
struct TaskIO {
    unsigned long long read,write,cancel;
};
static struct TaskIO io_base;

static struct TaskIO task_io(void) {
    struct TaskIO u={0};
    unsigned fields=0;
    char line[128];
    FILE *f=fopen("/proc/self/io","r");
    CHECK(f);
    while (fgets(line,sizeof line,f)) {
        if (sscanf(line,"read_bytes: %llu",&u.read)==1) fields|=1;
        if (sscanf(line,"write_bytes: %llu",&u.write)==1) fields|=2;
        if (sscanf(line,"cancelled_write_bytes: %llu",&u.cancel)==1) fields|=4;
    }
    CHECK(!ferror(f) && !fclose(f) && fields==7);
    return u;
}

static struct TaskIO io_delta(void) {
    struct TaskIO u=task_io();
    CHECK(u.read>=io_base.read && u.write>=io_base.write && u.cancel>=io_base.cancel);
    return (struct TaskIO){u.read-io_base.read,u.write-io_base.write,u.cancel-io_base.cancel};
}
