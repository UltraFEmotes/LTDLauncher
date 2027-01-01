/* ltdanswers.h - answers a mod keeps: for the whole island, or for one Mii. They are in the island's own folder, so its backups have
 * them too, and every island has its own.
 *
 *   ltd_remember(0, "town", "Sunny Bay");                 0 = the island
 *   ltd_remember(mii.id, "pronoun", "xe");                an LtdMii from ltd_miis()
 *   ltd_say("%s", ltd_remembered(mii.id, "pronoun", "they"));      the last one: when nothing was kept
 *
 * With ltdscene.h, every text of the game can use what was kept for the island: write [[town]] or [[town|our island]] in it. */
#ifndef LTDANSWERS_H
#define LTDANSWERS_H
#include "ltdmod.h"
#ifndef LTDS_SHARED                    /* one for the whole mod, however many of its files include this header */
#ifdef _WIN32
#define LTDS_SHARED __declspec(selectany)
#else
#define LTDS_SHARED __attribute__((weak, visibility("hidden")))
#endif
#endif
enum { LTD_ANSWERS = 600, LTDA_FILLED = 32, LTDA_LONG = 1200 };
typedef struct { char who[33], key[32], value[200]; } LtdAnswer;
typedef struct {
    LtdAnswer item[LTD_ANSWERS];
    volatile int count, ready;
    LtdLock lock;
    char file[80];
    uint16_t filled[LTDA_FILLED][LTDA_LONG];
    volatile int next;
} LtdaState;
LTDS_SHARED LtdaState ltda = {0};

static inline void ltda_copy(char *out, int size, const char *s) {      /* one line, no tabs; never half a letter at the end */
    int n = 0;
    for (; s && *s && n < size - 1; s++) out[n++] = (uint8_t)*s < 32 ? ' ' : *s;
    if (s && *s) { while (n && ((uint8_t)out[n - 1] & 0xC0) == 0x80) n--; if (n && (uint8_t)out[n - 1] >= 0xC0) n--; }
    out[n] = 0;
}
static inline LtdAnswer *ltda_find(const char *who, const char *key) {
    for (int i = 0; i < ltda.count; i++) if (!strcmp(ltda.item[i].who, who ? who : "") && !strcmp(ltda.item[i].key, key)) return &ltda.item[i];
    return 0;
}
static inline void ltda_load(const LtdApi *api) {                      /* with the lock held */
    if (ltda.ready) return;
    const char *name = api->mod_dir;
    for (const char *p = name; *p; p++) if ((*p == '/' || *p == '\\') && p[1]) name = p + 1;
    api->format(ltda.file, (int)sizeof ltda.file, "answers-%.60s.txt", name);
    for (char *p = ltda.file; *p; p++) if (*p == '/' || *p == '\\') *p = '-';
    FILE *f = ltd_open_island_file(api, ltda.file, "rb");
    char line[300];
    while (f && ltda.count < LTD_ANSWERS && fgets(line, sizeof line, f)) {
        char *key = strchr(line, '\t'), *value = key ? strchr(key + 1, '\t') : 0;
        if (!value) continue;
        *key++ = 0; *value++ = 0;
        value[strcspn(value, "\r\n")] = 0;
        LtdAnswer *a = &ltda.item[ltda.count++];
        ltda_copy(a->who, sizeof a->who, line); ltda_copy(a->key, sizeof a->key, key); ltda_copy(a->value, sizeof a->value, value);
    }
    if (f) fclose(f);
    __sync_synchronize();
    ltda.ready = 1;
}
/* Keeps an answer. An empty text forgets it. Returns 0 if it could not be kept. */
static inline int ltda_remember(const LtdApi *api, const char *who, const char *key, const char *value) {
    int ok = 0;
    ltd_lock(&ltda.lock);
    ltda_load(api);
    char k[32], v[200];
    ltda_copy(k, sizeof k, key); ltda_copy(v, sizeof v, value);
    LtdAnswer *a = ltda_find(who, k);
    if (!*v) { if (a) *a = ltda.item[--ltda.count]; }
    else {
        if (!a && ltda.count < LTD_ANSWERS) { a = &ltda.item[ltda.count]; ltda_copy(a->who, sizeof a->who, who); memcpy(a->key, k, sizeof k); ltda.count++; }
        if (a) memcpy(a->value, v, sizeof v);
    }
    if (a || !*v) {
        FILE *f = ltd_open_island_file(api, ltda.file, "wb");
        for (int i = 0; f && i < ltda.count; i++) {
            const char *part[6] = {ltda.item[i].who, "\t", ltda.item[i].key, "\t", ltda.item[i].value, "\n"};
            for (int j = 0; j < 6; j++) fwrite(part[j], 1, strlen(part[j]), f);
        }
        if (f) { fclose(f); ok = 1; }
    }
    ltd_unlock(&ltda.lock);
    return ok;
}
static inline const char *ltda_remembered(const LtdApi *api, const char *who, const char *key, const char *otherwise) {
    static char text[8][200];                                    /* a copy: good for the next 7 calls */
    static volatile int turn;
    char *out = text[(unsigned)__sync_fetch_and_add(&turn, 1) % 8];
    ltd_lock(&ltda.lock);
    ltda_load(api);
    LtdAnswer *a = ltda_find(who, key);
    if (a) memcpy(out, a->value, 200); else ltda_copy(out, 200, otherwise);
    ltd_unlock(&ltda.lock);
    return out;
}

/* [[key]] and [[key|otherwise]] in one of the game's texts. Returns the new text and its length, or 0 when there is nothing to fill in. */
static inline const uint16_t *ltda_fill(const LtdApi *api, const uint16_t *s, uint32_t *length) {
    uint32_t n = *length, i = 0, o = 0;
    while (i + 1 < n && !(s[i] == '[' && s[i + 1] == '[')) i++;
    if (i + 1 >= n || n >= LTDA_LONG) return 0;
    uint16_t *out = ltda.filled[(unsigned)__sync_fetch_and_add(&ltda.next, 1) % LTDA_FILLED];
    int changed = 0;
    for (i = 0; i < n && o < LTDA_LONG - 8;) {
        if (s[i] == 0x0E && i + 3 < n) {                         /* one of the game's own marks: 4 numbers and its data, as they are */
            uint32_t size = 4 + (s[i + 3] + 1u) / 2;
            if (i + size > n || o + size >= LTDA_LONG - 1) break;
            memcpy(out + o, s + i, 2 * size); o += size; i += size;
            continue;
        }
        if (s[i] == '[' && i + 1 < n && s[i + 1] == '[') {
            char key[32]; uint32_t j = i + 2, k = 0, bar;
            while (j < n && s[j] != ']' && s[j] != '|' && s[j] < 128 && k < 31) key[k++] = (char)s[j++];
            key[k] = 0; bar = j;
            while (j + 1 < n && !(s[j] == ']' && s[j + 1] == ']')) j++;
            if (k && j + 1 < n && (s[bar] == '|' || s[bar] == ']')) {
                const char *v = ltda_remembered(api, 0, key, "");
                if (*v || s[bar] == '|') {
                    if (!*v) for (uint32_t q = bar + 1; q < j && o < LTDA_LONG - 2; q++) out[o++] = s[q];
                    while (*v && o < LTDA_LONG - 3) {
                        uint32_t ch = (uint8_t)*v++; int more = ch < 0x80 ? 0 : ch < 0xE0 ? 1 : ch < 0xF0 ? 2 : 3;
                        if (more) ch &= 0x3Fu >> more;
                        while (more-- && *v) ch = ch << 6 | ((uint8_t)*v++ & 0x3F);
                        if (ch > 0xFFFF) { out[o++] = (uint16_t)(0xD7C0 + (ch >> 10)); ch = 0xDC00 | (ch & 0x3FF); }
                        out[o++] = (uint16_t)ch;
                    }
                    i = j + 2; changed = 1;
                    continue;
                }
            }
        }
        out[o++] = s[i++];
    }
    out[o] = 0;
    if (!changed || i < n) return 0;
    *length = o;
    return out;
}
#endif