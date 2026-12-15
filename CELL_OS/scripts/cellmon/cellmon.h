#ifndef CELLMON_H
#define CELLMON_H
#include <stdbool.h>
#include <stddef.h>
#include <time.h>

typedef unsigned long long U;
enum { PPE=2, SPUS=6, LANES=8, HISTORY=160, TASKS=192, JOBS=8, WIDTH=240, HEIGHT=68 };
typedef struct {
    U busy, wait, total;
    double pct, stall;
    char state[12];
    bool present;
} Lane;
typedef struct {
    int pid, threads, ai;
    U start, ticks, rss, maj;
    double pct, age;
    char name[38], state, role[36], run[40];
} Task;
typedef struct {
    char name[38], run[40], path[384];
    U start;
    int pid;
    double peak, rate;
    bool sweep;
    time_t when;
} Job;
typedef struct {
    double rate, first, wall, peak;
    int n;
    bool sweep;
    time_t when;
    char name[38], run[40];
} Result;
typedef struct {
    U hit, miss, irq, fb_ns, fb_start, sleeps, frame_bytes;
    int fb_pid;
    bool cache_ok, irq_ok;
} Video;
typedef struct {
    double at, uptime, load[3], spu_load, mhz;
    int contexts, active, runnable;
    Lane lane[LANES];
    Video video;
    U ram, avail, cache, swap[2], used[2], zrphys, pin, pout, maj, oom;
    U read, write, rx, tx, space, capacity, cpu;
    int nr, procs, threads;
    char link[20];
    Task tasks[TASKS];
} Sample;
typedef struct {
    double ppe, spu, ram, in, out, faults, rd, wr, rx, tx, overhead, elapsed;
    int alert, klog, histlen;
    bool lost, pending;
    int temp_mc[2]; /* Cell, RSX. Negative if the latest read failed. */
    double fb_irq, fb_cpu, blit, hits, misses, vram_read[HISTORY];
    double hist[LANES+2][HISTORY];
    Job jobs[JOBS];
    int njobs;
    Result result;
    Sample *s;
} Monitor;
extern Monitor mon;
extern int interval_ms;
extern bool paused, ascii_only;
double now(void);
void sample(void);
void render(int width, int height, bool reset, bool snapshot, bool plain);
#endif
