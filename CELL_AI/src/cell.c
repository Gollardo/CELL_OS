#include "model.h"

enum { N = 64, SEED = 42 };
static char prompt[] = "Once upon a time";
static float first_logits[VOCAB];

static double now(clockid_t clock) {
    struct timespec t;
    check(clock_gettime(clock, &t) == 0, "clock_gettime");
    return t.tv_sec + 1e-9 * t.tv_nsec;
}

typedef struct { long available, used_swap; } Memory;
static Memory memory(void) {
    FILE *f = fopen("/proc/meminfo", "r");
    long avail = -1, total = -1, free_kib = -1;
    char line[160];
    if (f) {
        while (fgets(line, sizeof line, f)) {
            if (sscanf(line, "MemAvailable: %ld", &avail)) continue;
            if (sscanf(line, "SwapTotal: %ld", &total)) continue;
            if (sscanf(line, "SwapFree: %ld", &free_kib)) break;
        }
        fclose(f);
    }
    return (Memory){avail, total < 0 || free_kib < 0 ? -1 : total - free_kib};
}

int main(int argc, char **argv) {
    check(argc == 4, "usage: cell MODEL TOKENIZER FIRST_LOGITS");
    Transformer t = {0};
    Tokenizer tok;
    Sampler sampler;
    int ids[sizeof prompt + 3], n = 0, generated[N];
    Memory before = memory(), peak = before;
    double cpu0 = now(CLOCK_PROCESS_CPUTIME_ID), start = now(CLOCK_MONOTONIC);
    load_model(&t, argv[1]);
    double loaded = now(CLOCK_MONOTONIC);
    validate_vocab(argv[2]);
    build_tokenizer(&tok, argv[2], VOCAB);
    build_sampler(&sampler, VOCAB, 0.0f, 1.0f, SEED);
    encode(&tok, prompt, 1, 0, ids, &n);
    check(n > 0 && n + N - 1 <= t.config.seq_len, "prompt size");
    double begin = now(CLOCK_MONOTONIC), first = 0;
    int token = ids[0];
    fputs(prompt, stdout);
    for (int pos = 0; pos < n + N - 1; pos++) {
        check(token >= 0 && token < VOCAB, "token out of range");
        float *logits = forward(&t, token, pos);
        for (int i = 0; i < VOCAB; i++) check(isfinite(logits[i]), "nonfinite logit");
        if (pos < n-1) {
            token = ids[pos+1];
        } else {
            int k = pos - n + 1;
            if (k == 0) memcpy(first_logits, logits, sizeof first_logits);
            int next = generated[k] = sample(&sampler, logits);
            check(next != 1 && next != 2, "unexpected early termination");
            safe_printf(decode(&tok, token, next));
            fflush(stdout);
            if (k == 0) first = now(CLOCK_MONOTONIC);
            token = next;
        }
        Memory m = memory();
        if (m.available < peak.available) peak.available = m.available;
        if (m.used_swap > peak.used_swap) peak.used_swap = m.used_swap;
    }
    double end = now(CLOCK_MONOTONIC), cpu = now(CLOCK_PROCESS_CPUTIME_ID) - cpu0;
    putchar('\n');
    check(!ferror(stdout), "text output");
    struct rusage ru;
    check(getrusage(RUSAGE_SELF, &ru) == 0, "getrusage");
    Memory after = memory();
    FILE *out = fopen(argv[3], "wb");
    check(out && fwrite(first_logits, sizeof first_logits, 1, out) == 1 && !fclose(out),
          "write first logits");
    fprintf(stderr, "{\"prompt\":\"%s\",\"seed\":%d,\"temperature\":0,"
        "\"prompt_tokens\":%d,\"generated\":%d,\"load_s\":%.6f,\"tokenizer_s\":%.6f,"
        "\"ttft_s\":%.6f,\"prefill_s\":%.6f,\"prefill_tps\":%.6f,"
        "\"decode_s\":%.6f,\"decode_tps\":%.6f,\"wall_s\":%.6f,"
        "\"cpu_s\":%.6f,\"cpu_percent\":%.2f,\"maxrss_kib\":%ld,"
        "\"available_before_kib\":%ld,\"available_min_kib\":%ld,\"available_after_kib\":%ld,"
        "\"swap_before_kib\":%ld,\"swap_peak_kib\":%ld,\"swap_after_kib\":%ld,"
        "\"nonfinite\":0,\"ids\":[",
        prompt, SEED, n, N, loaded-start, begin-loaded, first-start, first-begin,
        n/(first-begin), end-first, (N-1)/(end-first), end-start,
        cpu, 100*cpu/(end-start), ru.ru_maxrss,
        before.available, peak.available, after.available,
        before.used_swap, peak.used_swap, after.used_swap);
    for (int i = 0; i < N; i++) fprintf(stderr, "%s%d", i ? "," : "", generated[i]);
    fprintf(stderr, "]}\n");
    free_sampler(&sampler);
    free_tokenizer(&tok);
    free_transformer(&t);
    return 0;
}
