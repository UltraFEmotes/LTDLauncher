/* ltdmod.h - LTDSDK code mods: change the game's own code while it runs.
 *
 * A code mod is a Windows DLL named plugin.dll in the mod's folder, with one export, tomo_mod_init. The port loads the
 * plugin of every enabled mod before the game starts (mods in name order) and calls tomo_mod_init(api). With the api
 * a mod can:
 *   - hook a GAME function by its address: your function runs instead of it, and can call the original;
 *   - hook a SYSTEM function the game imports (nn::time, nn::hid, nn::fs, ...) by its symbol name;
 *   - read and write game memory directly (a game pointer is a normal pointer here);
 *   - call any game function.
 *
 * How the game's code looks to a mod. The game is ARM64 code converted to C. Every game function takes one argument, a
 * context holding the ARM64 registers. Arguments arrive in x[0]..x[7] (integers, pointers) and v[0]..v[7] (floats:
 * v[n].f[0]); the result goes back in x[0] (or v[0].f[0]); a large struct result is written to the address in x[8].
 *
 *   static LtdOrig orig_add;
 *   static void my_add(LtdCtx *c, void *user) {
 *       c->x[1] *= 2;                    // double the second argument
 *       orig_add(c);                     // then let the game do its work
 *   }
 *   LTD_EXPORT int tomo_mod_init(const LtdApi *api) {
 *       if (!api->hook(0x7100123456, my_add, 0, &orig_add)) api->log("my mod: hook refused");
 *       return 1;
 *   }
 *
 * Make one:   ltdkit code new --mod <folder>        Build it:   ltdkit code build <folder>   (-> <folder>\plugin.dll)
 * No Visual Studio is needed: the port's own LLVM builds it.
 *
 * Code mods are real programs: they run with the same rights as the game. Install them only from people you trust;
 * LTDLauncher asks before every visit that runs one. */
#ifndef LTDMOD_H
#define LTDMOD_H

#include <stdint.h>
#include <stddef.h>
#include <stdarg.h>
#ifndef _WIN32                 /* Linux and macOS (plugin.so): the C library's own headers */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#endif

#ifdef __cplusplus
extern "C" {
#endif

#ifdef _WIN32
#define LTD_EXPORT __declspec(dllexport)
#else
#define LTD_EXPORT __attribute__((visibility("default")))
#endif

typedef union {
    uint8_t b[16];
    uint16_t h[8];
    uint32_t w[4];
    uint64_t d[2];
    float f[4];
    double df[2];
} LtdV128;

/* The ARM64 registers of the thread running game code. Do not change the layout (it is the port's). */
typedef struct {
    uint64_t x[32];          /* x[0]..x[7] arguments, x[0] result, x[8] result address, x[30] return address, x[31] stack */
    LtdV128 v[32];           /* v[0]..v[7] float arguments, v[0] float result */
    uint32_t N, Z, C, V;
    uint64_t tpidr;
    uint64_t port[7];        /* the port's own, leave them alone: they are here so that a copy (LtdCtx mine = *c;) has room for them */
} LtdCtx;

typedef void (*LtdOrig)(LtdCtx *c);                  /* the original of a hooked game function: call it as orig(c) */
typedef void (*LtdHook)(LtdCtx *c, void *user);      /* your replacement; user is what you passed when hooking */

typedef struct LtdApi {
    int version;                                     /* 2 or more: everything below is there */
    uint32_t game_text_size;                         /* 0x25ce6a0 = game 1.0.0, 0x256d250 = 1.0.4 (function addresses differ) */
    /* Replace the game function at addr (0x71........, as in a disassembly of main.elf). *orig gets the original.
     * Returns 0 when that function cannot be hooked. */
    int (*hook)(uint64_t addr, LtdHook repl, void *user, LtdOrig *orig);
    /* Run the game code at addr with the registers in c: arguments in c->x[0..7], result in c->x[0]. Use the context
     * your hook was given (it holds the game thread's stack). */
    void (*call)(LtdCtx *c, uint64_t addr);
    void (*log)(const char *fmt, ...);                /* printf-style line in the game's log (logs\game_*.log) */
    const char *mod_dir;                             /* this mod's folder (read your own settings files from it) */
    /* ---- version 2 ---- */
    /* Hook a system function the game imports, by its symbol, e.g.
     * "_ZN2nn4time25AdjustableUserSystemClock14GetCurrentTimeEPNS0_9PosixTimeE". The hook takes effect before the game's
     * first instruction; *orig is filled in then with the previous handler: run it with call(c, *orig). */
    int (*hook_import)(const char *symbol, LtdHook repl, void *user, uint64_t *orig);
    uint64_t (*import_address)(const char *symbol);  /* callable with call(); 0 when the game does not import it */
    int (*format)(char *out, size_t size, const char *fmt, ...);   /* snprintf */
    const char *game_version;                        /* "1.0.0" or "1.0.4" */
} LtdApi;

/* Your mod's entry point: install hooks here and return 1 (0 = could not start). Runs once, before the game starts. */
LTD_EXPORT int tomo_mod_init(const LtdApi *api);

/* ---- game memory: a guest address is a host address ---- */
static inline uint8_t  ltd_read8 (uint64_t a) { return *(volatile uint8_t *)(uintptr_t)a; }
static inline uint16_t ltd_read16(uint64_t a) { uint16_t v; __builtin_memcpy(&v, (void *)(uintptr_t)a, 2); return v; }
static inline uint32_t ltd_read32(uint64_t a) { uint32_t v; __builtin_memcpy(&v, (void *)(uintptr_t)a, 4); return v; }
static inline uint64_t ltd_read64(uint64_t a) { uint64_t v; __builtin_memcpy(&v, (void *)(uintptr_t)a, 8); return v; }
static inline float    ltd_readf (uint64_t a) { float v;    __builtin_memcpy(&v, (void *)(uintptr_t)a, 4); return v; }
static inline void ltd_write8 (uint64_t a, uint8_t v)  { *(volatile uint8_t *)(uintptr_t)a = v; }
static inline void ltd_write16(uint64_t a, uint16_t v) { __builtin_memcpy((void *)(uintptr_t)a, &v, 2); }
static inline void ltd_write32(uint64_t a, uint32_t v) { __builtin_memcpy((void *)(uintptr_t)a, &v, 4); }
static inline void ltd_write64(uint64_t a, uint64_t v) { __builtin_memcpy((void *)(uintptr_t)a, &v, 8); }
static inline void ltd_writef (uint64_t a, float v)    { __builtin_memcpy((void *)(uintptr_t)a, &v, 4); }
static inline float ltd_argf(LtdCtx *c, int n) { return c->v[n].f[0]; }
static inline void ltd_retf(LtdCtx *c, float v) { c->v[0].d[0] = 0; c->v[0].d[1] = 0; c->v[0].f[0] = v; }

/* ---- a few C library and Windows functions (code build links ucrtbase.dll and kernel32.dll; sdk-tools\codemod\lib) ---- */
#ifdef _WIN32
void *malloc(size_t n);
void *calloc(size_t n, size_t size);
void *realloc(void *p, size_t n);
void free(void *p);
void *memcpy(void *d, const void *s, size_t n);
void *memmove(void *d, const void *s, size_t n);
void *memset(void *d, int v, size_t n);
int memcmp(const void *a, const void *b, size_t n);
size_t strlen(const char *s);
int strcmp(const char *a, const char *b);
int strncmp(const char *a, const char *b, size_t n);
char *strchr(const char *s, int c);
char *strstr(const char *s, const char *t);
int atoi(const char *s);
double atof(const char *s);
long strtol(const char *s, char **end, int base);
unsigned long long strtoull(const char *s, char **end, int base);
char *strcpy(char *d, const char *s); char *strncpy(char *d, const char *s, size_t n);
char *strcat(char *d, const char *s); char *strncat(char *d, const char *s, size_t n);
char *strrchr(const char *s, int c); char *strtok(char *s, const char *sep);
size_t strcspn(const char *s, const char *set); size_t strspn(const char *s, const char *set);
double strtod(const char *s, char **end); float strtof(const char *s, char **end);
unsigned long strtoul(const char *s, char **end, int base); long long strtoll(const char *s, char **end, int base);
int tolower(int c); int toupper(int c); int isalpha(int c); int isdigit(int c); int isspace(int c);
void qsort(void *p, size_t n, size_t size, int (*order)(const void *, const void *));
void *bsearch(const void *key, const void *p, size_t n, size_t size, int (*order)(const void *, const void *));
int rand(void); void srand(unsigned seed); int abs(int v);
float sqrtf(float x); float sinf(float x); float cosf(float x); float floorf(float x);
#define fabsf __builtin_fabsf                        /* ucrtbase.dll has no function of that name */
double sqrt(double x); double sin(double x); double cos(double x); double floor(double x); double fabs(double x);
float powf(float x, float y); float expf(float x); float logf(float x); float log2f(float x); float log10f(float x);
float fmodf(float x, float y); float tanf(float x); float asinf(float x); float acosf(float x); float atanf(float x); float atan2f(float y, float x);
float ceilf(float x); float roundf(float x); long lroundf(float x); float cbrtf(float x);
double pow(double x, double y); double exp(double x); double log(double x); double fmod(double x, double y); double tan(double x);
double atan(double x); double atan2(double y, double x); double ceil(double x); double round(double x); double hypot(double x, double y);
typedef struct _iobuf FILE;
FILE *fopen(const char *path, const char *mode);
size_t fread(void *p, size_t size, size_t n, FILE *f);
size_t fwrite(const void *p, size_t size, size_t n, FILE *f);
char *fgets(char *s, int n, FILE *f);
int fclose(FILE *f);
int fputs(const char *s, FILE *f); int fseek(FILE *f, long offset, int from); long ftell(FILE *f); int fflush(FILE *f); int feof(FILE *f);
int remove(const char *path); int rename(const char *from, const char *to); int _mkdir(const char *path); char *getenv(const char *name);
#define SEEK_SET 0
#define SEEK_CUR 1
#define SEEK_END 2
long long _time64(long long *t);
static inline long long ltd_time(void) { return _time64(0); }        /* the real clock, seconds since 1970 */
int *_localtime64(const long long *clock);
static inline int ltd_today(void) { long long now = _time64(0); const int *t = _localtime64(&now); return t ? (t[5] + 1900) * 10000 + (t[4] + 1) * 100 + t[3] : 0; }      /* 20270131 = January 31, 2027 */
__declspec(dllimport) void __stdcall Sleep(unsigned long ms);
__declspec(dllimport) unsigned long __stdcall GetTickCount(void);
__declspec(dllimport) unsigned long __stdcall GetCurrentThreadId(void);
__declspec(dllimport) unsigned long __stdcall GetEnvironmentVariableA(const char *name, char *out, unsigned long size);
#else
static inline long long ltd_time(void) { return (long long)time(0); }
static inline int ltd_today(void) { time_t now = time(0); struct tm t; return localtime_r(&now, &t) ? (t.tm_year + 1900) * 10000 + (t.tm_mon + 1) * 100 + t.tm_mday : 0; }
static inline void Sleep(unsigned long ms) { struct timespec t = {(time_t)(ms / 1000), (long)(ms % 1000) * 1000000L}; nanosleep(&t, 0); }
static inline unsigned long GetTickCount(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (unsigned long)(uint32_t)((uint64_t)t.tv_sec * 1000u + (uint64_t)t.tv_nsec / 1000000u); }
#endif

/* The game runs on several threads. For a value with one copy per thread write __thread in front of it; around data that
 * two threads may change at once: static LtdLock lock; ltd_lock(&lock); ... ltd_unlock(&lock); */
typedef volatile int LtdLock;
static inline void ltd_pause(void) {
#ifdef __aarch64__            /* a Mac with Apple silicon */
    __asm__ volatile("yield");
#else
    __builtin_ia32_pause();
#endif
}
static inline void ltd_lock(LtdLock *l) { while (__sync_lock_test_and_set(l, 1)) while (*l) ltd_pause(); }
static inline void ltd_unlock(LtdLock *l) { __sync_lock_release(l); }
/* The number the game makes out of a name (murmur3). */
static inline uint32_t ltd_hash(const char *s) {
    uint32_t n = (uint32_t)strlen(s), h = 0, k, i;
    for (i = 0; i + 4 <= n; i += 4) { memcpy(&k, s + i, 4); k *= 0xcc9e2d51u; k = k << 15 | k >> 17; h ^= k * 0x1b873593u; h = h << 13 | h >> 19; h = h * 5 + 0xe6546b64u; }
    for (k = 0; n > i; n--) k = k << 8 | (uint8_t)s[n - 1];
    k *= 0xcc9e2d51u; k = k << 15 | k >> 17; h ^= k * 0x1b873593u; h ^= (uint32_t)strlen(s);
    h ^= h >> 16; h *= 0x85ebca6bu; h ^= h >> 13; h *= 0xc2b2ae35u; return h ^ h >> 16;
}

/* Read a small text file of your mod's folder (e.g. settings) into buf; returns its length, or -1. */
static inline int ltd_read_mod_file(const LtdApi *api, const char *name, char *buf, int size) {
    char path[600];
#ifdef _WIN32
    api->format(path, sizeof path, "%s\\%s", api->mod_dir, name);
#else
    api->format(path, sizeof path, "%s/%s", api->mod_dir, name);
    for (char *p = path; *p; p++) if (*p == '\\') *p = '/';
#endif
    FILE *f = fopen(path, "rb");
    if (!f || size < 1) return -1;
    int n = (int)fread(buf, 1, (size_t)size - 1, f);
    fclose(f);
    buf[n < 0 ? 0 : n] = 0;
    return n;
}

/* Your mod's settings (settings.json): what the player chose in LTDLauncher, behind the gear on your mod's card. The last
 * argument is the answer when the mod runs without the launcher; keep it the same as the default in settings.json.
 *   if (ltd_setting_has(api, "weather", "Snow", 1)) ...        one of several (multi)
 *   int amount = ltd_setting_int(api, "amount", 5);            a slider
 *   if (ltd_setting_on(api, "music", 1)) ...                   a toggle
 *   uint32_t c = ltd_setting_color(api, "sky", 0xFF8000);      0xRRGGBB
 *   const char *name = ltd_setting(api, "name", "Bob");        a text, or the option of a choice */
static inline const char *ltd_setting(const LtdApi *api, const char *id, const char *otherwise) {
    static char text[36864];
    static volatile int ready;
    static LtdLock lock;
    if (!ready) {
        ltd_lock(&lock);
        if (!ready) {
            int n = ltd_read_mod_file(api, "ltd-settings.txt", text, (int)sizeof text - 1);
            if (n < 0) n = 0;
            for (int i = 0; i < n; i++) if (text[i] == '\n' || text[i] == '\r') text[i] = 0;        /* one text after the other */
            text[n] = text[n + 1] = 0;
            __sync_synchronize();
            ready = n + 1;
        }
        ltd_unlock(&lock);
    }
    size_t len = strlen(id);
    for (const char *p = text, *end = text + ready - 1; p < end; p += strlen(p) + 1)
        if (!strncmp(p, id, len) && p[len] == '=') return p + len + 1;
    return otherwise;
}
static inline int ltd_setting_on(const LtdApi *api, const char *id, int otherwise) { return !strcmp(ltd_setting(api, id, otherwise ? "on" : "off"), "on"); }
static inline int ltd_setting_int(const LtdApi *api, const char *id, int otherwise) {
    const char *v = ltd_setting(api, id, 0);
    int n = 0, minus = v && *v == '-';
    if (!v || !(v[minus] >= '0' && v[minus] <= '9')) return otherwise;
    for (v += minus; *v >= '0' && *v <= '9'; v++) n = n * 10 + (*v - '0');
    return minus ? -n : n;
}
static inline int ltd_setting_has(const LtdApi *api, const char *id, const char *option, int otherwise) {
    const char *v = ltd_setting(api, id, 0);
    size_t len = strlen(option);
    if (!v) return otherwise;
    for (;;) {
        if (!strncmp(v, option, len) && (v[len] == 0 || v[len] == '|')) return 1;
        while (*v && *v != '|') v++;
        if (!*v++) return 0;
    }
}
static inline uint32_t ltd_setting_color(const LtdApi *api, const char *id, uint32_t otherwise) {
    const char *v = ltd_setting(api, id, 0);
    uint32_t c = 0;
    if (!v || *v != '#' || strlen(v) != 7) return otherwise;
    while (*++v) c = c << 4 | (uint32_t)(*v <= '9' ? *v - '0' : (*v | 32) - 'a' + 10);
    return c;
}

/* Files your mod keeps for each island (its choices for these Miis, ...): they are in the island's own folder, so they are in its
 * backups too. Name them after your mod. Both return the number of bytes, or -1. */
static inline FILE *ltd_open_island_file(const LtdApi *api, const char *name, const char *mode) {
    char path[600];
#ifdef _WIN32
    char island[520];
    unsigned long n = GetEnvironmentVariableA("SSBU_USERDATA", island, sizeof island);
    if (!n || n >= sizeof island) return 0;
#else
    const char *island = getenv("SSBU_USERDATA");
    if (!island) return 0;
#endif
    api->format(path, sizeof path, "%s/%s", island, name);
    return fopen(path, mode);
}
static inline int ltd_read_island_file(const LtdApi *api, const char *name, char *buf, int size) {
    FILE *f = size > 0 ? ltd_open_island_file(api, name, "rb") : 0;
    if (!f) return -1;
    int n = (int)fread(buf, 1, (size_t)size - 1, f);
    fclose(f);
    buf[n] = 0;
    return n;
}
static inline int ltd_write_island_file(const LtdApi *api, const char *name, const char *text, int size) {
    FILE *f = ltd_open_island_file(api, name, "wb");
    if (!f) return -1;
    int n = (int)fwrite(text, 1, (size_t)size, f);
    fclose(f);
    return n;
}

#ifdef __cplusplus
}
#endif
#endif
