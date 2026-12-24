/* Code probe: look into the running game. Write commands into probe.txt (in this mod's folder) while the game runs; the answers
 * are in the game's log, every line starts with "probe:".
 *
 *   hook 0x71........ 5 [name] [x0=1234]   the next 5 calls of this function: its arguments and who called it (again: 5
 *                                  more). With x0= (or x1= ... x7=, hex) only the calls with this argument count.
 *   dump 0x........ 64             64 bytes of memory (hex)
 *   text 0x........                the text at this address
 *   write 0x........ 01 02 ff      change bytes in memory
 *   watch 0x........ 8 [w]         which code reads (or with w: only writes) these 1, 2, 4 or 8 bytes: each place once
 *   unwatch                        stop watching
 *   mark anything                  a line of your own in the log
 *
 * Lines that begin with # are for you. Each line runs once. Add lines at the end; emptying the file starts over. A hook in the middle of the game is a small risk:
 * a function that runs at that very moment can crash the game. Use a copy of your island. */
#include "ltdmod.h"
#ifndef _WIN32
#error "The code probe uses the debugging functions of Windows. It does not work on Linux."
#endif
static const LtdApi *api;
#define MAX 64
static struct { uint64_t addr; volatile int left; LtdOrig orig; char name[40]; int reg; uint64_t want; } probe[MAX];
static int nprobe;

__declspec(dllimport) int __stdcall ReadProcessMemory(void *, const void *, void *, size_t, size_t *);
static int peek(uint64_t a, void *out, int n) { return ReadProcessMemory((void *)(intptr_t)-1, (const void *)(uintptr_t)a, out, n, 0) != 0; }   /* never crashes */

static void who_called(const uint64_t *x, char *out, int size) {  /* the chain of return addresses on the game's stack */
    uint64_t fp = x[29], sp = x[31], next[2]; int n = 0;
    n += api->format(out + n, size - n, "%llx", (unsigned long long)x[30]);
    for (int i = 0; i < 24 && fp >= sp && fp < sp + 0x40000 && !(fp & 7) && n < size - 24; i++) {
        if (!peek(fp, next, 16) || (next[1] >> 32) != 0x71) break;
        n += api->format(out + n, size - n, " < %llx", (unsigned long long)next[1]);
        if (next[0] <= fp) break;
        fp = next[0];
    }
}
static void on_call(LtdCtx *c, void *user) {
    int i = (int)(uintptr_t)user;
    int k = probe[i].left > 0 && (probe[i].reg < 0 || c->x[probe[i].reg] == probe[i].want) ? __sync_fetch_and_sub(&probe[i].left, 1) : 0;
    uint64_t a[8]; float f[4];
    if (k > 0) {
        char who[700];
        for (int j = 0; j < 8; j++) a[j] = c->x[j];
        for (int j = 0; j < 4; j++) f[j] = c->v[j].f[0];
        who_called(c->x, who, sizeof who);
        api->log("probe: %s(%llx, %llx, %llx, %llx, %llx, %llx, %llx, %llx; %d %d %d %d /1000) on thread %lu from %s", probe[i].name, a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7],
                 (int)(f[0] * 1000), (int)(f[1] * 1000), (int)(f[2] * 1000), (int)(f[3] * 1000), GetCurrentThreadId(), who);
    }
    probe[i].orig(c);
    if (k > 0) api->log("probe: %s -> %llx; %d /1000", probe[i].name, (unsigned long long)c->x[0], (int)(c->v[0].f[0] * 1000));
}
/* watch: the processor itself stops at every access to the watched bytes (its debug registers) and Windows tells us */
typedef struct { uint8_t a[48]; uint32_t flags; uint8_t b[20]; uint64_t dr[4], dr6, dr7; uint8_t c[128]; uint64_t rip; uint8_t d[976]; } __attribute__((aligned(16))) WinRegs;
typedef struct { uint32_t code; } *WinError;
typedef struct { uint32_t size, usage, id, process; long prio, delta; uint32_t flags; } WinThread;
__declspec(dllimport) void *__stdcall AddVectoredExceptionHandler(unsigned long, long (__stdcall *)(void **));
__declspec(dllimport) void *__stdcall CreateToolhelp32Snapshot(unsigned long, unsigned long);
__declspec(dllimport) int __stdcall Thread32First(void *, WinThread *);
__declspec(dllimport) int __stdcall Thread32Next(void *, WinThread *);
__declspec(dllimport) void *__stdcall OpenThread(unsigned long, int, unsigned long);
__declspec(dllimport) unsigned long __stdcall SuspendThread(void *);
__declspec(dllimport) unsigned long __stdcall ResumeThread(void *);
__declspec(dllimport) int __stdcall GetThreadContext(void *, WinRegs *);
__declspec(dllimport) int __stdcall SetThreadContext(void *, const WinRegs *);
__declspec(dllimport) unsigned long __stdcall GetCurrentProcessId(void);
__declspec(dllimport) int __stdcall CloseHandle(void *);
static uint64_t seen[256]; static volatile int nseen; static uint64_t watched;
/* the game library's own list of functions: which game function is this machine code? */
__declspec(dllimport) void *__stdcall GetModuleHandleA(const char *);
__declspec(dllimport) void *__stdcall GetProcAddress(void *, const char *);
static uint64_t which_function(uint64_t code) {
    static const struct { uint64_t addr, code; } *list; static const int *count;
    if (!list) {
        const uint8_t *p = GetProcAddress(GetModuleHandleA("tomodachi_game.dll"), "game_bind"); int k = 0;
        for (int i = 0; p && i < 120 && k < 2; i++) if (p[i] == 0x48 && p[i + 1] == 0x8d && p[i + 2] == 5) { const uint8_t *q = p + i + 7 + *(const int *)(p + i + 3); if (k++) count = (const int *)q; else list = (const void *)q; }
        if (k < 2) { list = 0; return 0; }
    }
    uint64_t best = 0, at = 0;
    for (int i = 0; i < *count; i++) if (list[i].code <= code && list[i].code > best) { best = list[i].code; at = list[i].addr; }
    return code - best < 0x200000 ? at : 0;
}
static long __stdcall on_access(void **e) {
    if (((WinError)e[0])->code != 0x80000004u) return 0;
    WinRegs *r = e[1];
    r->dr6 = 0;
    if (!watched) { r->dr7 = 0; return -1; }                          /* unwatch: every thread lets go by itself */
    for (int i = 0; i < nseen && i < 256; i++) if (seen[i] == r->rip) return -1;
    int i = __sync_fetch_and_add(&nseen, 1);
    if (i < 256) {
        seen[i] = r->rip;
        char who[500]; who[0] = 0;
        const uint64_t *reg = (const uint64_t *)r->c; uint64_t x[32];       /* one of the processor's registers points to the game's */
        for (int j = 0; j < 16; j++)
            if (j != 4 && peek(reg[j] + offsetof(LtdCtx, x), x, sizeof x) && (x[30] >> 32) == 0x71 && x[31] > 0x10000 && !(x[31] & 15) && x[29] >= x[31] && x[29] < x[31] + 0x100000) { who_called(x, who, sizeof who); break; }
        api->log("probe: %llx used in %llx, called from %s", (unsigned long long)watched, (unsigned long long)which_function(r->rip), who[0] ? who : "?");
    }
    return -1;
}
static void watch(uint64_t a, int size, int only_writes) {
    static int on; static WinRegs r; int k = 0;
    if (!on) { on = 1; AddVectoredExceptionHandler(1, on_access); }
    watched = a; nseen = 0;
    void *snap = CreateToolhelp32Snapshot(4, 0); WinThread t; t.size = sizeof t;
    for (int ok = Thread32First(snap, &t); ok; ok = Thread32Next(snap, &t)) {
        if (t.process != GetCurrentProcessId() || t.id == GetCurrentThreadId()) continue;
        void *h = OpenThread(0x001a, 0, t.id); if (!h) continue;      /* suspend, read and set its registers */
        SuspendThread(h); r.flags = 0x100010;
        if (GetThreadContext(h, &r)) {
            r.flags = 0x100010; r.dr[0] = a; r.dr6 = 0;
            r.dr7 = a ? 1 | (uint64_t)(only_writes ? 1 : 3) << 16 | (uint64_t)(size == 1 ? 0 : size == 2 ? 1 : size == 4 ? 3 : 2) << 18 : 0;
            k += SetThreadContext(h, &r) != 0;
        }
        ResumeThread(h); CloseHandle(h);
    }
    CloseHandle(snap);
    if (a) api->log("probe: watching %d bytes at %llx in %d threads", size, (unsigned long long)a, k);
}
static void run(char *line) {
    char *w[24]; int n = 0;
    for (char *p = strtok(line, " \t\r"); p && n < 24; p = strtok(0, " \t\r")) w[n++] = p;
    if (!n || w[0][0] == '#') return;
    uint8_t b[256];
    uint64_t a = n > 1 ? strtoull(w[1], 0, 16) : 0;
    if (!strcmp(w[0], "hook") && a) {
        int i = 0, left = n > 2 ? atoi(w[2]) : 5;
        while (i < nprobe && probe[i].addr != a) i++;
        if (i == MAX) { api->log("probe: no more than %d hooks", MAX); return; }
        if (i == nprobe) {
            probe[i].addr = a; api->format(probe[i].name, sizeof probe[i].name, "%s", n > 3 ? w[3] : w[1]);
            if (!api->hook(a, on_call, (void *)(uintptr_t)i, &probe[i].orig)) { api->log("probe: %s cannot be hooked", w[1]); return; }
            nprobe++;
        }
        probe[i].reg = -1;
        for (int j = 3; j < n; j++) if (w[j][0] == 'x' && w[j][2] == '=') { probe[i].want = strtoull(w[j] + 3, 0, 16); probe[i].reg = w[j][1] - '0'; }
        probe[i].left = left; api->log("probe: watching %s", probe[i].name);
    } else if (!strcmp(w[0], "dump") && a) {
        int len = n > 2 ? atoi(w[2]) : 64;
        for (int o = 0; o < len; o += 32) {
            char h[120]; int k = 0, here = len - o < 32 ? len - o : 32;
            if (!peek(a + o, b, here)) { api->log("probe: nothing can be read at %llx", (unsigned long long)a + o); return; }
            for (int j = 0; j < here; j++) k += api->format(h + k, sizeof h - k, j % 4 == 3 ? "%02x " : "%02x", b[j]);
            api->log("probe: %llx +%03x: %s", (unsigned long long)a, o, h);
        }
    } else if (!strcmp(w[0], "text") && a) { if (peek(a, b, 200)) api->log("probe: text %.200s", (const char *)b); else api->log("probe: nothing can be read at %s", w[1]); }
    else if (!strcmp(w[0], "write") && a && !peek(a, b, 1)) api->log("probe: nothing is at %s", w[1]);
    else if (!strcmp(w[0], "write") && a) { for (int j = 2; j < n; j++) ltd_write8(a + j - 2, (uint8_t)strtoul(w[j], 0, 16)); api->log("probe: wrote %d byte(s) at %s", n - 2, w[1]); }
    else if (!strcmp(w[0], "watch") && a) watch(a, n > 2 ? atoi(w[2]) : 8, n > 3 && w[3][0] == 'w');
    else if (!strcmp(w[0], "unwatch")) watched = 0;
    else if (!strcmp(w[0], "mark")) api->log("probe: ---- %s %s %s", n > 1 ? w[1] : "", n > 2 ? w[2] : "", n > 3 ? w[3] : "");
    else api->log("probe: not understood: %s", w[0]);
}
static unsigned long __stdcall reader(void *u) {
    static char buf[16384]; int done = 0; (void)u;
    for (;;) {
        Sleep(200);
        int n = ltd_read_mod_file(api, "probe.txt", buf, sizeof buf);
        if (n < done) done = 0;
        while (n > 0 && done < n) {
            char *nl = strchr(buf + done, '\n'); if (!nl) break;
            *nl = 0; char line[400]; api->format(line, sizeof line, "%s", buf + done); done = (int)(nl - buf) + 1;
            run(line);
        }
    }
    return 0;
}
__declspec(dllimport) void *__stdcall CreateThread(void *, size_t, unsigned long (__stdcall *)(void *), void *, unsigned long, unsigned long *);
LTD_EXPORT int tomo_mod_init(const LtdApi *a) {
    api = a; CreateThread(0, 0, reader, 0, 0, 0);
    api->log("probe: ready, waiting for %s\\probe.txt", api->mod_dir);
    return 1;
}