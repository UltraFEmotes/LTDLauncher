/* The hook table's code for macOS on Apple silicon (#included by hook_host.c, which holds the table itself and the x86-64 form).
 *
 *   function entry:  b site                                    (4 bytes; the instruction they held is in the trampoline)
 *   site:            x16 = [head]; br x16                      in the game library's own room for this (hook_islands.c)
 *   trampoline:      the moved instruction; b back behind it   = "the original"; right behind the site
 *   layer:           [calls]++; x1 = [user]; br [fn]           fn = the replacement, or, when removed, `orig`
 *
 * x16 and x17 are free at a function's entry (the linker's own jumps use them there). Every one of game 1.0.0's lifted functions
 * starts with an instruction that does not depend on where it is (measured 2026-12-24).
 *
 * Two things differ from the x86-64 form because of the system:
 *   - No memory is writable and executable at once. The layers' code is in MAP_JIT memory, which each thread opens for itself
 *     while it writes; the words that change (head, fn, user, calls) are in ordinary memory.
 *   - A signed code page cannot be changed. The page is copied, the copy gets the new code, and it is mapped over the page in one
 *     step: threads that run code of that page see the old or the new one. */
#include <dlfcn.h>
#include <pthread.h>
#include "hook_macpage.h"

#define HK_ISLANDS 4096                                /* as in hook_islands.c */

/* `b` from `at` to `to`; 0 when it is out of reach */
static uint32_t hk_b(const uint8_t *at, const uint8_t *to) {
    int64_t d = to - at;
    return d > -0x8000000ll && d < 0x8000000ll ? 0x14000000u | ((uint32_t)(d >> 2) & 0x3ffffffu) : 0;
}
/* x16 = the address `to`, by code at `at` (2 instructions, +-4 GB) */
static void hk_x16(uint32_t *w, const uint8_t *at, const uint8_t *to) {
    int64_t pages = (int64_t)((uint64_t)(uintptr_t)to >> 12) - (int64_t)((uint64_t)(uintptr_t)at >> 12);
    w[0] = 0x90000010u | (uint32_t)(pages & 3) << 29 | (uint32_t)(pages >> 2 & 0x7ffff) << 5;       /* adrp x16, to */
    w[1] = 0x91000210u | (uint32_t)((uintptr_t)to & 0xfff) << 10;                                   /* add x16, x16, :lo12:to */
}

/* Can the entry instruction at `src` be moved? Its word goes to `dst`; *out = 4: it is a `b` (the whole function is a jump to
 * another one), 8: it needs the way back behind it. Returns the bytes it takes at the entry (4), or 0 with a reason. */
static int hk_move(const uint8_t *src, uint8_t *dst, int *out, const char **why, int dry) {
    uint32_t i;
    (void)dry;
    memcpy(&i, src, 4);
    memcpy(dst, &i, 4);
    *out = i >> 26 == 0x05 ? 4 : 8;
    if (i >> 26 == 0x25 || i >> 24 == 0x54 || (i & 0x7c000000u) == 0x34000000u || (i & 0x1f000000u) == 0x10000000u || (i & 0x3b000000u) == 0x18000000u || i >> 16 == 0) {
        *why = "entry instruction depends on its place";       /* bl, b.cond, cbz/tbz, adr/adrp, ldr literal, udf */
        return 0;
    }
    return 4;
}

/* `bytes` of code and `data` bytes of data for a layer (a layer reaches everything: `near` is the x86-64 form's) */
static uint8_t *hk_alloc(const uint8_t *near, size_t bytes, size_t data, uint8_t **dp) {
    static uint8_t *words;                             /* the newest pool's data */
    int k = g_hk_pools - 1;
    (void)near;
    if (k < 0 || g_hk_pool[k].used + bytes > HK_POOL_BYTES || g_hk_pool[k].data + data > HK_POOL_BYTES) {
        if (g_hk_pools >= 1024) return NULL;
        uint8_t *p = mmap(NULL, HK_POOL_BYTES, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANON | MAP_JIT, -1, 0);
        uint8_t *w = mmap(NULL, HK_POOL_BYTES, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (p == MAP_FAILED || w == MAP_FAILED) return NULL;
        k = g_hk_pools++;
        g_hk_pool[k].base = p; g_hk_pool[k].used = g_hk_pool[k].data = 0; words = w;
    }
    uint8_t *p = g_hk_pool[k].base + g_hk_pool[k].used;
    *dp = words + g_hk_pool[k].data;
    g_hk_pool[k].used += bytes; g_hk_pool[k].data += data;
    return p;
}

/* first hook on this function: site and trampoline in the library's room, and the jump at the entry */
static HkSite *hk_site_make(uint64_t addr, uint8_t *target) {
    static uint8_t *islands;
    static uint64_t *heads;
    static int used;
    if (!islands) {                                    /* the library that holds the functions, asked by one of them */
        Dl_info lib;
        void *h = dladdr(target, &lib) ? dlopen(lib.dli_fname, RTLD_NOW | RTLD_NOLOAD) : NULL;
        heads = h ? dlsym(h, "hook_heads") : NULL;
        islands = heads ? dlsym(h, "hook_islands") : NULL;
        if (!islands) { snprintf(g_hk_error, sizeof g_hk_error, "the game library has no room for hooks: build it again (scripts/setup.py)"); return NULL; }
    }
    if (used == HK_ISLANDS) { snprintf(g_hk_error, sizeof g_hk_error, "hook table full"); return NULL; }
    const char *why = "";
    uint8_t *mem = islands + 32 * used, *head = (uint8_t *)(heads + used);
    uint32_t code[8] = {0}, jump = hk_b(target, mem);
    int w = 0;
    hk_x16(code, mem, head);
    code[2] = 0xF9400210u;                             /* ldr x16, [x16] */
    code[3] = 0xD61F0200u;                             /* br x16 */
    uint32_t moved[2] = {0};
    if (!jump) why = "out of reach";
    if (!jump || !hk_move(target, (uint8_t *)moved, &w, &why, 1)) {
        snprintf(g_hk_error, sizeof g_hk_error, "function at %llx cannot be hooked: %s (first bytes %02x %02x %02x %02x)", (unsigned long long)addr, why, target[0], target[1], target[2], target[3]);
        return NULL;
    }
    code[4] = w == 4 ? hk_b(mem + 16, target + ((int64_t)((uint64_t)moved[0] << 38) >> 36)) : moved[0];
    code[5] = hk_b(mem + 20, target + 4);
    uint64_t tramp = (uint64_t)(uintptr_t)(mem + 16);  /* no layer yet: the site runs the original */
    memcpy(head, &tramp, 8);
    if (!code[4] || !code[5] || !hk_patch(mem, code, sizeof code) || !hk_patch(target, &jump, 4)) {
        snprintf(g_hk_error, sizeof g_hk_error, "cannot write the code page of %llx", (unsigned long long)addr);
        return NULL;
    }
    used++;
    HkSite *s = calloc(1, sizeof *s);
    s->addr = addr; s->target = target; s->mem = mem; s->head = head; s->moved = 4; s->tramp = (ImportFn)(void *)(mem + 16);
    memcpy(s->saved, moved, 4);
    *hk_site_slot(addr) = s;
    return s;
}

/* a layer's code at m; its data at d: fn +0, user +8, calls +16 */
static void hk_layer_code(uint8_t *m, const uint8_t *d) {
    uint32_t c[10] = {
        0x58000110u,                                   /* ldr x16, [pc + 32]: d */
        0xF9400A11u,                                   /* ldr x17, [x16, #16] */
        0x91000631u,                                   /* add x17, x17, #1 */
        0xF9000A11u,                                   /* str x17, [x16, #16] */
        0xF9400601u,                                   /* ldr x1, [x16, #8] */
        0xF9400210u,                                   /* ldr x16, [x16] */
        0xD61F0200u,                                   /* br x16 */
        0xD4200000u};
    memcpy(c + 8, &d, 8);
    pthread_jit_write_protect_np(0);
    memcpy(m, c, sizeof c);
    pthread_jit_write_protect_np(1);
    sys_icache_invalidate(m, sizeof c);
}
