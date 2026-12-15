#pragma once
/* CELL PPE, llama2.c FP32 v0, TinyStories 15M only. Inputs in native byte order. */
#define _GNU_SOURCE
#include <stdint.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <float.h>
#define TESTING
#include "run.c"

_Static_assert(sizeof(Config) == 28 && sizeof(float) == 4 &&
               FLT_RADIX == 2 && FLT_MANT_DIG == 24, "need binary32");
enum { VOCAB = 32000 };

static void check(int ok, const char *why) {
    if (!ok) {
        fprintf(stderr, "ERROR %s\n", why);
        exit(1);
    }
}

static void load_model(Transformer *t, const char *name) {
    const Config expected = {288, 768, 6, 6, 6, VOCAB, 256};
    struct stat st;
    t->fd = open(name, O_RDONLY);
    check(t->fd >= 0 && !fstat(t->fd, &st) && S_ISREG(st.st_mode)
          && st.st_size == 60816028, "bad model length");
    t->file_size = st.st_size;
    t->data = mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE, t->fd, 0);
    check(t->data != MAP_FAILED, "mmap");
    memcpy(&t->config, t->data, sizeof(Config));
    check(!memcmp(&expected, &t->config, sizeof(Config)), "model shape or endian");
    float *weights = t->data + 7;
    memory_map_weights(&t->weights, &t->config, weights, 1);
    /* Include page-in in load time, avoid a second copy, check every FP32 word. */
    for (size_t i = 0; i < (st.st_size-sizeof(Config))/sizeof(float); i++)
        check(isfinite(weights[i]), "nonfinite weight");
    malloc_run_state(&t->state, &t->config);
}

static void validate_vocab(const char *name) {
    FILE *f = fopen(name, "rb");
    int n, len;
    float score;
    char word[27];
    check(f && fread(&n, 4, 1, f) == 1 && n == 27, "tokenizer header or endian");
    for (int i = 0; i < VOCAB; i++) {
        check(fread(&score, 4, 1, f) == 1 && isfinite(score) &&
              fread(&len, 4, 1, f) == 1 && len > 0 && len <= n &&
              fread(word, 1, len, f) == (size_t)len, "bad tokenizer record");
    }
    check(fgetc(f) == EOF && !ferror(f), "extra tokenizer data");
    fclose(f);
}
