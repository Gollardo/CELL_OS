/* Linux device counters are system-wide. Admission also charges exact bytes
 * issued by this loader, so cached reads do not hide an expensive workload. */
#include <limits.h>
#define MIB UINT64_C(1048576)
struct Usage {
    uint64_t read,write;
    long avail,in,out,oom,vram,zram,cell,rsx;
};
static struct Usage initial,latest;
static long step_avail,min_avail,max_cell,max_rsx,max_vram;
static uint64_t allowed,admitted,read_limit,write_limit;
static int max_steps,total_steps;
static double deadline;

#ifdef __powerpc64__
static long read_number(const char *file) {
    long v=0;
    FILE *f=fopen(file,"r");
    CHECK(f && fscanf(f,"%ld",&v)==1 && !fclose(f));
    return v;
}

static struct Usage sample(void) {
    struct Usage u={.in=-1,.out=-1,.oom=-1,.vram=-1,.zram=-1};
    unsigned long long r,w;
    char line[512],name[128];
    long val;
    FILE *f=fopen("/sys/block/cellr1/stat","r");
    CHECK(f && fscanf(f,"%*s%*s%llu%*s%*s%*s%llu",&r,&w)==2 && !fclose(f));
    u.read=r*512;
    u.write=w*512;
    f=fopen("/proc/meminfo","r");
    CHECK(f);
    while (fgets(line,sizeof line,f)) if (sscanf(line,"MemAvailable: %ld",&u.avail)==1) break;
    CHECK(!fclose(f));
    f=fopen("/proc/vmstat","r");
    CHECK(f);
    while (fgets(line,sizeof line,f)) {
        if (sscanf(line,"pswpin %ld",&val)==1) u.in=val;
        if (sscanf(line,"pswpout %ld",&val)==1) u.out=val;
        if (sscanf(line,"oom_kill %ld",&val)==1) u.oom=val;
    }
    CHECK(!fclose(f));
    f=fopen("/proc/swaps","r");
    CHECK(f && fgets(line,sizeof line,f));
    while (fgets(line,sizeof line,f)) {
        CHECK(sscanf(line,"%127s%*s%*s%ld",name,&val)==2);
        if (!strcmp(name,"/dev/ps3vram")) u.vram=val;
        else if (!strcmp(name,"/dev/zram0")) u.zram=val;
        else CHECK(0 && "unexpected swap device");
    }
    CHECK(!fclose(f) && u.in>=0 && u.out>=0 && u.oom>=0 && u.vram>=0 && u.zram>=0);
    CHECK(getenv("CELL_TEMP") && getenv("RSX_TEMP"));
    u.cell=read_number(getenv("CELL_TEMP"));
    u.rsx=read_number(getenv("RSX_TEMP"));
    return u;
}
#else
/* Local arithmetic tests have no PS3 counters. Never substitute host metrics. */
static struct Usage sample(void) { return (struct Usage){.avail=LONG_MAX}; }
#endif

static const char *guard(void) {
    struct Usage u=sample();
    latest=u;
    if (u.avail<step_avail) step_avail=u.avail;
    if (u.avail<min_avail) min_avail=u.avail;
    if (u.cell>max_cell) max_cell=u.cell;
    if (u.rsx>max_rsx) max_rsx=u.rsx;
    if (u.vram>max_vram) max_vram=u.vram;
    if (u.read<initial.read || u.write<initial.write) return "counter_reset";
    if (u.read-initial.read>=read_limit) return "device_reads";
    if (u.write-initial.write>=write_limit) return "device_writes";
    if (u.oom!=initial.oom) return "oom";
    if (u.avail<32768 || u.vram>225280 || u.zram>initial.zram+8192) return "memory";
#ifdef __powerpc64__
    if (u.cell<1000 || u.rsx<1000 || u.cell>=70000 || u.rsx>=70000) return "temperature";
#endif
    if (tick()>=deadline) return "deadline";
    return NULL;
}
#ifdef CELL_METER
#include "meter.h"
#endif
static void stats(const char *type,const char *reason) {
#ifdef CELL_METER
    struct TaskIO counters=io_delta();
#endif
    printf("{\"event\":\"%s\",\"reason\":\"%s\",\"steps\":%d,\"logical\":%llu,"
           "\"hdd_read\":%llu,\"hdd_write\":%llu,\"min_available_kib\":%ld,"
           "\"pswpin\":%ld,\"pswpout\":%ld,\"vram_kib\":%ld,\"max_vram_kib\":%ld,"
#ifdef CELL_METER
           "\"task_read\":%llu,\"task_write\":%llu,\"task_cancel\":%llu,"
#endif
           "\"zram_kib\":%ld,\"cell_mC\":%ld,\"rsx_mC\":%ld}\n",
           type,reason,total_steps,(unsigned long long)admitted,
           (unsigned long long)(latest.read-initial.read),(unsigned long long)(latest.write-initial.write),
           min_avail,latest.in-initial.in,latest.out-initial.out,latest.vram,max_vram,
#ifdef CELL_METER
           counters.read,counters.write,counters.cancel,
#endif
           latest.zram,max_cell,max_rsx);
    fflush(stdout);
}
static void require_guard(void) {
    const char *s=guard();
    if (s) {
        stats("abort",s);
        exit(3);
    }
}
static const char *admit(uint64_t request,int count) {
    const char *s=guard();
    if (s) return s;
    if (count>max_steps-total_steps) return "tokens";
    if (request>allowed-admitted) return "logical_reads";
    if (request>read_limit-(latest.read-initial.read)) return "device_reserve";
    return NULL;
}
