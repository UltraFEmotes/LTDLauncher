/* ltdvoice.h - accents: a Mii speaks with the voice of another country (game 1.0.0).
 *
 *   static int accent(uint64_t mii) { return ltd_has_quirk(mii, "British") ? LTD_BRITISH : LTD_OWN_VOICE; }
 *
 *   in tomo_mod_init:   ltd_voice_init(api, accent);
 *
 * The game holds a speech engine for every language it can be played in, and each reads any text by the rules of its own language.
 * So the French one reads English lines with a French accent. The words, the pitch and the speed stay the Mii's own.
 * accent() is asked before each line of a Mii. An engine is loaded when the first Mii needs it (3 to 11 MB, a blink of an eye);
 * when that fails, the Mii speaks as always. */
#ifndef LTDVOICE_H
#define LTDVOICE_H
#include "ltdmod.h"

enum { LTD_OWN_VOICE = 0, LTD_AMERICAN = 1, LTD_LATIN_AMERICAN = 2, LTD_CANADIAN_FRENCH = 3, LTD_JAPANESE = 4 /* the game says 0 */, LTD_BRITISH = 5, LTD_SPANISH = 6, LTD_FRENCH = 7, LTD_GERMAN = 8,
       LTD_ITALIAN = 9, LTD_DUTCH = 11, LTD_KOREAN = 13, LTD_CHINESE = 14, LTD_TAIWANESE = 15, LTDV_ALL = 16 };
typedef int (*LtdAccentOf)(uint64_t mii);

/* ---- what the game has (1.0.0) ---- */
#define LTDV_MIIS     0x710396c778ull        /* the list that every reference to a Mii points into: {id, place} */
#define LTDV_LOAD     0x7100600becull        /* language, speaker, database, its size, 0, 0: an engine is ready */
#define LTDV_ASKED    0x7100153e90ull        /* a line is asked for: its speakers get their numbers */
#define LTDV_LINE     0x710043def4ull        /* a voice thread begins that line; it knows the number only */
#define LTDV_SPEAK    0x7100443cecull        /* language, format, text, ...: the next piece of sound */
#define LTDV_LIPS     0x7100443870ull        /* language, ..., channel: how the mouth moves */
#define LTDV_READ     0x7100acb220ull        /* where to, how many bytes, from where in the database: every engine reads its data with this */
#define LTDV_DATA     0x71036cf360ull        /* ... from the database that was loaded last. The only thing the engines share, and why each needs its own here */
#define LTDV_DEPTH    0x710044632cull        /* how deep a voice is, from the Mii's slider and the language. Asked with the speaker's voice + 8 */
#define LTDV_TABLES   0x71032ccde0ull        /* where the game keeps the numbers for its language ... */
#define LTDV_FOR_LANG 0x710033077cull        /* ... finds them (0: none) ... */
#define LTDV_RATE     0x710204dd84ull        /* ... and the one for the depth */
#define LTDV_MEMORY   0x7103a88720ull        /* all engines share this memory; the game gives it 24 MB, enough for four or five */
#define LTDV_MORE     (96u << 20)

static struct {
    const LtdApi *api;
    LtdAccentOf accent;
    LtdOrig asked, line, speak, lips, read_data, depth;
    uint64_t memory, open_file, open, size, read, close;
    char folder[300];                        /* where the game's own voice came from, up to "VoiceText/" */
    int own;                                 /* the engine the game itself speaks with, 0: not known yet */
    volatile int state[LTDV_ALL];            /* of each engine: 0 not asked for yet, 1 ready, 2 not to be had */
    uint32_t language[LTDV_ALL];
    uint64_t data[LTDV_ALL];
    int channel[16];
    struct { volatile uint32_t number; int accent; } speaker[64];      /* the last ones asked for */
    LtdLock lock;
    volatile int loading, speaking;          /* never both: loading moves LTDV_DATA */
} ltdv;
static __thread int ltdv_now;                /* the engine at work on this thread, 0 = the game's own */

/* The game's object of a Mii, or 0 when it isn't there any more. */
static inline uint64_t ltd_mii_body(uint64_t mii) {
    uint64_t list = ltd_read64(LTDV_MIIS), items = list ? ltd_read64(list + 8) : 0;
    uint32_t place = mii ? ltd_read32(mii + 4) : ~0u;
    if (!items || place >= ltd_read32(list) || ltd_read32(items + 16 * (uint64_t)place + 4) != ltd_read32(mii)) return 0;
    return ltd_read64(items + 16 * (uint64_t)place + 8);
}
/* Does this Mii have the little quirk, and is it in use? The name is the one in HabitParam, or the one you gave to `quirk clone --as`. */
static inline int ltd_has_quirk(uint64_t mii, const char *quirk) {
    uint64_t body = ltd_mii_body(mii);
    int32_t to = body ? (int32_t)ltd_read32(body + 184) : 0;
    uint32_t want = ltd_hash(quirk);
    if (!to) return 0;
    uint64_t node = ltd_read64(body + 184 + (uint64_t)(int64_t)to + 48);
    for (int steps = 0; node && steps < 64; steps++) {
        uint32_t key = ltd_read32(node + 24);
        if (key == want) return ltd_read8(node + 28) && ltd_read8(node + 29);
        node = ltd_read64(want < key ? node : node + 8);
    }
    return 0;
}

static const char *const LTDV_NAMES[LTDV_ALL] = {0, "ASHLEY", "GLORIA", "CHLOE", "HIKARI", "BRIDGET", "LOLA", "ROXANE", "LENA", "ELISA", 0, "ANNE", 0, "HYERYUN", "HONG", "YAFANG"};

static void ltdv_more_memory(LtdCtx *c, void *unused) {
    (void)unused;
    if (c->x[0] == LTDV_MEMORY && c->x[2] < LTDV_MORE) {
        char *more = malloc(LTDV_MORE + 4096u);
        if (more) { c->x[1] = ((uintptr_t)more + 4095) & ~(uintptr_t)4095; c->x[2] = LTDV_MORE; }
    }
    ltdv.api->call(c, ltdv.memory);
}
static void ltdv_open_file(LtdCtx *c, void *unused) {
    const char *path = (const char *)(uintptr_t)c->x[1], *at = path && !ltdv.folder[0] ? strstr(path, "VoiceText/tts_") : 0;
    (void)unused;
    if (at && (size_t)(at - path) < sizeof ltdv.folder - 60) { char f[300]; memcpy(f, path, (size_t)(at - path) + 10); f[at - path + 10] = 0; strcpy(ltdv.folder, f); }
    if (at && !ltdv.own) for (int i = 1; i < LTDV_ALL; i++) if (LTDV_NAMES[i] && strstr(at, LTDV_NAMES[i])) ltdv.own = i;
    ltdv.api->call(c, ltdv.open_file);
}
static void ltdv_read_data(LtdCtx *c, void *unused) {
    uint64_t data = ltdv.data[ltdv_now];
    (void)unused;
    if (!data) { ltdv.read_data(c); return; }
    memcpy((void *)(uintptr_t)c->x[0], (const void *)(uintptr_t)(data + (uint64_t)(int64_t)(int32_t)c->x[2]), (size_t)(int64_t)(int32_t)c->x[1]);
    c->x[0] = 1;
}
static int ltdv_load(LtdCtx *c, int which) {
    const LtdApi *api = ltdv.api;
    LtdCtx keep = *c;
    int ok = 0;
    uint64_t room = (keep.x[31] - 1024) & ~15ull, handle = room, size = room + 16;       /* below what the game's thread uses */
    char path[400];
    if (!LTDV_NAMES[which] || !ltdv.folder[0]) return 0;
    api->format(path, sizeof path, "%stts_single_db(D32-%s).vtdb2", ltdv.folder, LTDV_NAMES[which]);
    c->x[31] = room; c->x[0] = handle; c->x[1] = (uintptr_t)path; c->x[2] = 1; api->call(c, ltdv.open);
    if (!(uint32_t)c->x[0]) {
        uint64_t file = ltd_read64(handle);
        ltd_write64(size, 0); *c = keep; c->x[31] = room; c->x[0] = size; c->x[1] = file; api->call(c, ltdv.size);
        uint64_t n = ltd_read64(size);
        char *data = n && n < 64u << 20 ? malloc(n + 4096) : 0, *start = (char *)(((uintptr_t)data + 4095) & ~(uintptr_t)4095);
        if (data) {
            *c = keep; c->x[31] = room; c->x[0] = file; c->x[1] = 0; c->x[2] = (uintptr_t)start; c->x[3] = n; api->call(c, ltdv.read);
            if (!(uint32_t)c->x[0]) {
                uint64_t own = ltd_read64(LTDV_DATA);
                ltdv.language[which] = which == LTD_JAPANESE ? 0 : (uint32_t)which; *c = keep; c->x[31] = room;
                c->x[0] = (uintptr_t)&ltdv.language[which]; c->x[1] = 0xffffffffu; c->x[2] = (uintptr_t)start; c->x[3] = n; c->x[4] = c->x[5] = 0;
                api->call(c, LTDV_LOAD); ok = !(uint32_t)c->x[0];
                if (ok) ltdv.data[which] = ltd_read64(LTDV_DATA);
                ltd_write64(LTDV_DATA, own);
            }
            if (!ok) free(data);
        }
        *c = keep; c->x[31] = room; c->x[0] = file; api->call(c, ltdv.close);
    }
    *c = keep;
    api->log("voice: the %s engine %s", LTDV_NAMES[which], ok ? "is ready" : "could not be loaded, the Mii speaks as always");
    return ok;
}
/* Everything slow happens here, before the voice threads know of the line. */
static void ltdv_asked(LtdCtx *c, void *unused) {
    uint64_t line = c->x[0], who = c->x[2], miis = ltd_read64(who + 8);
    int32_t n = (int32_t)ltd_read32(who);
    int accent[16] = {0};
    (void)unused;
    for (int32_t i = 0; miis && i < n && i < 16; i++) {
        uint64_t mii = ltd_read64(miis + 8 * (uint64_t)i);
        int a = ltd_mii_body(mii) ? ltdv.accent(mii) : 0;
        if (a <= 0 || a >= LTDV_ALL || a == ltdv.own) continue;
        ltd_lock(&ltdv.lock);
        if (!ltdv.state[a]) {
            __sync_fetch_and_add(&ltdv.loading, 1);
            while (__sync_fetch_and_add(&ltdv.speaking, 0)) Sleep(1);
            ltdv.state[a] = ltdv_load(c, a) ? 1 : 2;
            __sync_fetch_and_sub(&ltdv.loading, 1);
        }
        ltd_unlock(&ltdv.lock);
        accent[i] = ltdv.state[a] == 1 ? a : 0;
    }
    ltdv.asked(c);
    uint64_t list = ltd_read64(line + 16);
    n = (int32_t)ltd_read32(line + 8);
    for (int32_t i = 0; list && i < n && i < 16; i++) {
        uint64_t one = ltd_read64(list + 8 * (uint64_t)i);
        uint32_t number = one ? ltd_read32(one + 8) : 0, at = number & 63;
        if (!number) continue;
        ltdv.speaker[at].accent = accent[i]; __sync_synchronize(); ltdv.speaker[at].number = number;
    }
}
/* Every language's engine has a speaker of its own, and the game makes each a little deeper or higher so that a Mii sounds alike in
 * all of them. With an accent it is the number of the accent's language that has to go in. */
static void ltdv_depth(LtdCtx *c, void *unused) {
    static const float RATE[LTDV_ALL] = {0, 1.2f, 1.12f, 1.1f, 1.0f, 1.2f, 1.1f, 1.22f, 1.22f, 1.13f, 0, 1.18f, 0, 1.12f, 1.0f, 1.0f};
    uint64_t one = c->x[0] - 8, voice = ltd_read64(one + 32), all = voice ? ltd_read64(voice + 5152) : 0;
    uint64_t speaker = all ? ltd_read64(all + 8 * (uint64_t)ltd_read32(one + 4)) : 0;
    uint32_t number = speaker ? ltd_read32(ltd_read64(speaker) + 16) : 0;
    int which = number && ltdv.speaker[number & 63].number == number ? ltdv.speaker[number & 63].accent : 0;
    (void)unused;
    ltdv.depth(c);
    if (!which) return;
    LtdCtx keep = *c;
    float own = 1.0f;
    c->x[0] = ltd_read64(ltd_read64(LTDV_TABLES));
    ltdv.api->call(c, LTDV_FOR_LANG);
    if (c->x[0]) { ltdv.api->call(c, LTDV_RATE); own = ltd_readf(c->x[0]); }
    *c = keep;
    if (own > 0.5f && own < 2.0f) ltd_retf(c, ltd_argf(c, 0) / own * RATE[which]);
}
static void ltdv_line(LtdCtx *c, void *unused) {
    uint64_t voice = ltd_read64(ltd_read64(c->x[0] + 8) + 8);
    uint32_t number = ltd_read32(ltd_read64(ltd_read64(ltd_read64(voice + 5152))) + 16), channel = ltd_read32(ltd_read64(voice)) + 1;
    (void)unused;
    if (channel < 16) ltdv.channel[channel] = number && ltdv.speaker[number & 63].number == number ? ltdv.speaker[number & 63].accent : 0;
    ltdv.line(c);
}
/* One step of an engine: x0 points to its language. */
static void ltdv_step(LtdCtx *c, uint32_t channel, LtdOrig step) {
    int which = channel < 16 ? ltdv.channel[channel] : 0;
    if (which) c->x[0] = (uintptr_t)&ltdv.language[which];
    for (;;) {
        __sync_fetch_and_add(&ltdv.speaking, 1);
        if (!__sync_fetch_and_add(&ltdv.loading, 0)) break;
        __sync_fetch_and_sub(&ltdv.speaking, 1);
        Sleep(1);
    }
    ltdv_now = which; step(c); ltdv_now = 0;
    __sync_fetch_and_sub(&ltdv.speaking, 1);
}
static void ltdv_speak(LtdCtx *c, void *unused) { (void)unused; ltdv_step(c, ltd_read32(c->x[31] + 24), ltdv.speak); }
static void ltdv_lips(LtdCtx *c, void *unused) { (void)unused; ltdv_step(c, (uint32_t)c->x[2], ltdv.lips); }
/* Call it once in tomo_mod_init. Returns 1, or 0 when this is not game 1.0.0. */
static int ltd_voice_init(const LtdApi *api, LtdAccentOf accent) {
    if (strcmp(api->game_version, "1.0.0")) { api->log("voice: accents need game 1.0.0"); return 0; }
    ltdv.api = api; ltdv.accent = accent;
    ltdv.open = api->import_address("_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci");
    ltdv.size = api->import_address("_ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE");
    ltdv.read = api->import_address("_ZN2nn2fs8ReadFileENS0_10FileHandleElPvm");
    ltdv.close = api->import_address("_ZN2nn2fs9CloseFileENS0_10FileHandleE");
    return ltdv.open && ltdv.size && ltdv.read && ltdv.close
        && api->hook_import("_ZN2nn3mem17StandardAllocator10InitializeEPvm", ltdv_more_memory, 0, &ltdv.memory)
        && api->hook_import("_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci", ltdv_open_file, 0, &ltdv.open_file)
        && api->hook(LTDV_ASKED, ltdv_asked, 0, &ltdv.asked) && api->hook(LTDV_LINE, ltdv_line, 0, &ltdv.line) && api->hook(LTDV_READ, ltdv_read_data, 0, &ltdv.read_data)
        && api->hook(LTDV_SPEAK, ltdv_speak, 0, &ltdv.speak) && api->hook(LTDV_LIPS, ltdv_lips, 0, &ltdv.lips)
        && api->hook(LTDV_DEPTH, ltdv_depth, 0, &ltdv.depth);
}
#endif