/* Linux user space only. Count resident file pages before exec and wait4
 * counters afterwards. Never drop global caches or change perf permissions. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/perf_event.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>

static void fail(const char *s) { perror(s); exit(2); }

static void residency(const char *file, int cold, long *pages, long *hot) {
    int fd = open(file, O_RDONLY);
    struct stat st;
    if (fd < 0 || fstat(fd, &st) || st.st_size <= 0) fail(file);
    long page = sysconf(_SC_PAGESIZE);
    long n = (st.st_size + page - 1) / page;
    unsigned char *v = malloc(n);
    if (!v) fail("malloc");
    if (cold) {
        int rc = posix_fadvise(fd, 0, 0, POSIX_FADV_DONTNEED);
        if (rc) { errno = rc; fail("fadvise"); }
    }
    void *p = mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
    if (p == MAP_FAILED || mincore(p, st.st_size, v)) fail("mincore");
    *pages = n;
    *hot = 0;
    for (long i = 0; i < n; ++i) *hot += v[i] & 1;
    munmap(p, st.st_size);
    close(fd);
    free(v);
}

int main(int argc, char **argv) {
    if (argc != 6 || (strcmp(argv[1],"cold") && strcmp(argv[1],"warm"))) return 2;
    int cold = !strcmp(argv[1], "cold");
    long n, hot, nt, ht;
    residency(argv[3], cold, &n, &hot);
    residency(argv[4], cold, &nt, &ht);
    struct perf_event_attr a = {.size = sizeof a, .type = PERF_TYPE_HARDWARE,
        .config = PERF_COUNT_HW_CPU_CYCLES, .exclude_kernel = 1, .exclude_hv = 1,
        .disabled = 1};
    int fd = syscall(SYS_perf_event_open, &a, 0, -1, -1, 0);
    int perf_errno = fd < 0 ? errno : 0;
    if (fd >= 0) close(fd);
    pid_t pid = fork();
    if (pid < 0) fail("fork");
    if (!pid) { execv(argv[2], argv+2); perror("exec"); _exit(127); }
    int status;
    struct rusage ru;
    if (wait4(pid, &status, 0, &ru) != pid) fail("wait4");
    if (!WIFEXITED(status) || WEXITSTATUS(status)) return 1;
    FILE *f = fopen("usage.json", "w");
    if (!f) fail("usage");
    fprintf(f, "{\"model_pages\":%ld,\"model_hot\":%ld,\"tokenizer_pages\":%ld,"
            "\"tokenizer_hot\":%ld,\"minor\":%ld,\"major\":%ld,\"inblock\":%ld,"
            "\"voluntary\":%ld,\"involuntary\":%ld,\"perf_cycles_errno\":%d}\n",
            n, hot, nt, ht, ru.ru_minflt, ru.ru_majflt, ru.ru_inblock,
            ru.ru_nvcsw, ru.ru_nivcsw, perf_errno);
    return fclose(f) != 0;
}
