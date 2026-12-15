/* A dialogue in a TinyStories scene. One in-memory session, no transcript. */
#include "model.h"
#include <errno.h>

enum { WINDOW = 256, REPLY = 64, LINE = 512 };
typedef struct {
    int ids[WINDOW], ends[WINDOW];
    int used, cached, turns;
} Conversation;

static void reset(Conversation *c) {
    *c = (Conversation){.ids = {1}, .used = 1};  /* BOS */
}

/* Drop whole exchanges, not fragments. Rebuild the shortened KV cache only
   when a full window would otherwise overflow. Keep recomputation small. */
static void reserve(Conversation *c, int need) {
    if (c->used + need <= WINDOW) return;
    int remove = 0, drop = 0;
    while (c->used - drop + need > WINDOW || c->used - drop > 80) {
        check(remove < c->turns, "history bounds");
        drop = c->ends[remove++] - 1;
    }
    memmove(c->ids+1, c->ids+1+drop, (c->used-1-drop)*sizeof(int));
    c->used -= drop;
    c->turns -= remove;
    for (int i = 0; i < c->turns; ++i) c->ends[i] = c->ends[i+remove] - drop;
    c->cached = 0;
    puts("Контекст заполнен. Убраны самые старые реплики.");
}

static int predict(Transformer *t, Conversation *c, Sampler *sampler) {
    check(c->cached < c->used && c->used <= WINDOW, "window");
    float *scores = NULL;
    while (c->cached < c->used) {
        int pos = c->cached++, id = c->ids[pos];
        check(id >= 0 && id < VOCAB, "token id");
        scores = forward(t, id, pos);
    }
    for (int i = 0; i < VOCAB; i++) check(isfinite(scores[i]), "nonfinite logit");
    int id = sample(sampler, scores);
    check(id >= 0 && id < VOCAB, "sample");
    return id;
}

static void reply(Transformer *t, Tokenizer *tok, Sampler *sampler,
                  Conversation *c, char *line) {
    char text[LINE+64];
    int ids[sizeof text + 3], n = 0;
    const char *verb = line[strlen(line)-1] == '?' ? "asked" : "said";
    for (char *p = line; *p; ++p) if (*p == '"') *p = 39;
    int size = snprintf(text, sizeof text, "Tom %s, \"%s\" Lily said, \"", verb, line);
    check(size > 0 && (size_t)size < sizeof text, "prompt length");
    encode(tok, text, 0, 0, ids, &n);
    int close_quote = str_lookup("\"", tok->sorted_vocab, VOCAB);
    check(close_quote >= 3, "missing quote");
    int need = n + REPLY + 1;
    if (need + 1 > WINDOW) {
        puts("Реплика слишком длинная для контекста. Сократите её.");
        return;
    }
    reserve(c, need);
    memcpy(c->ids + c->used, ids, n*sizeof(int));
    c->used += n;
    fputs("Lily › ", stdout);
    fflush(stdout);
    int spoken = 0, closed = 0, k = 0;
    for (; k < REPLY; ++k) {
        int id = predict(t, c, sampler);
        if (id < 3) break;
        const char *piece = decode(tok, c->ids[c->used-1], id);
        size_t end = strcspn(piece, "\"\r\n");
        for (size_t i = 0; i < end; i++) {
            unsigned char ch = piece[i];
            if (ch < 32 || ch == 127 || (!spoken && ch == ' ')) continue;
            putchar(ch);
            spoken = 1;
        }
        fflush(stdout);
        if (piece[end]) {
            if (piece[end] == '"' && !piece[end+1]) {
                c->ids[c->used++] = id;
                closed = 1;
            }
            break;
        }
        c->ids[c->used++] = id;
    }
    if (!closed) c->ids[c->used++] = close_quote;
    c->ends[c->turns++] = c->used;
    if (!spoken || k == REPLY) fputs("…", stdout);
    putchar('\n');
}

static void help(void) {
    puts("Вы играете за Тома. Пишите Лили по-английски, например What is your favorite color?");
    puts("/reset — начать заново    /help — подсказка    /exit — выйти");
}

int main(int argc, char **argv) {
    check(argc == 3 || argc == 4, "usage: cell-chat MODEL TOKENIZER [SEED]");
    unsigned long long seed = (unsigned long long)time(NULL);
    if (argc == 4) {
        char *end;
        errno = 0;
        seed = strtoull(argv[3], &end, 10);
        check(!errno && isdigit((unsigned char)argv[3][0]) && !*end && seed, "invalid seed");
    }
    Transformer t = {0};
    Tokenizer tok;
    Sampler sampler;
    Conversation history;
    load_model(&t, argv[1]);
    check(t.config.seq_len == WINDOW, "window size");
    validate_vocab(argv[2]);
    build_tokenizer(&tok, argv[2], VOCAB);
    build_sampler(&sampler, VOCAB, 0.65f, 0.9f, seed);
    check(sampler.probindex != NULL, "sampler memory");
    reset(&history);
    puts("CELL  ·  TinyStories 15M  ·  Диалог");
    help();
    char line[LINE+2];
    for (;;) {
        fputs("\nВы › ", stdout);
        fflush(stdout);
        if (!fgets(line, sizeof line, stdin)) break;
        if (!strchr(line, '\n') && !feof(stdin)) {
            int ch;
            while ((ch = getchar()) != EOF && ch != '\n') {}
            puts("Слишком длинная строка. Введите короткую реплику.");
            continue;
        }
        size_t n = strlen(line);
        while (n && isspace((unsigned char)line[n-1])) line[--n] = 0;
        char *s = line + strspn(line, " \t");
        if (!*s) continue;
        if (!strcmp(s, "/exit") || !strcmp(s, "/quit")) break;
        if (!strcmp(s, "/reset") || !strcmp(s, "/new")) {
            reset(&history);
            puts("Новый диалог.");
        } else if (*s == '/') help();
        else reply(&t, &tok, &sampler, &history, s);
    }
    putchar('\n');
    free_sampler(&sampler);
    free_tokenizer(&tok);
    free_transformer(&t);
    return 0;
}
