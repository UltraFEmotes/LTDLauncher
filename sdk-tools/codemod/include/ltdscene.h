/* ltdscene.h - scenes: the game's own message windows, questions and money, written like a little script (game 1.0.0).
 *
 *   static void scene(void *data) {
 *       ltd_say("Welcome! It is %d o'clock.", hour);
 *       if (ltd_ask("Do you want to buy a hat?", "No", "Yes")) { ltd_money(-500); ltd_say("It suits you."); }
 *   }
 *
 *   in tomo_mod_init:   ltd_scene_init(api);
 *   in a hook:          ltd_scene(scene, 0);       (0 = another scene is still running)
 *
 * A scene has a thread of its own, so it may wait for the player as long as it likes: the game goes on. That is also why a scene
 * must not call the game's functions itself. ltd_on_game() runs a function of yours on the game's thread and waits for it.
 *
 * ltd_every_frame(function) calls a function of yours once per frame, on the game's thread, with or without a scene. */
#ifndef LTDSCENE_H
#define LTDSCENE_H
#include "ltdmod.h"
#ifndef _WIN32
#include <pthread.h>
#else
__declspec(dllimport) void *__stdcall CreateThread(void *security, size_t stack, unsigned long (__stdcall *start)(void *), void *data, unsigned long flags, unsigned long *id);
__declspec(dllimport) int __stdcall CloseHandle(void *handle);
#endif

enum { LTD_TEXT = 1200, LTD_LINE = 34, LTD_LINES = 5 };      /* a window holds 5 lines of 34 letters or more; longer texts get more windows */
typedef struct { int number; uint64_t mii; char name[100]; } LtdMii;       /* a resident: 0 to 69, the game's Mii, its name */

/* ---- what the game has (1.0.0) ---- */
#define LTDG_SCREENS     0x710528e108ull                       /* the list of screens */
#define LTDG_SCREEN      0x71007c5b74ull                       /* that list, the hash of a screen's name: the screen */
#define LTDG_IS_OPEN     0x71008145e8ull                       /* screen: is it open, and done with its opening? */
#define LTDG_IS_CLOSED   0x710231d170ull
#define LTDG_PRESSED     0x710215b888ull                       /* screen, button number */
#define LTDG_CHOSEN      0x710215b7d4ull                       /* the same, for the list of answers */
#define LTDG_ONE_BUTTON  0x710207cf2cull                       /* message window: OK (button 2) */
#define LTDG_TWO_BUTTONS 0x710207d290ull                       /* message window, text of the left one (2), of the right one (1) */
#define LTDG_MESSAGE     0x710207d45cull                       /* message window, text, 0 */
#define LTDG_ANSWERS     0x7102143f68ull                       /* list of answers, how many: 1 to 4 */
#define LTDG_ANSWER      0x7102143fbcull                       /* list of answers, number, text, 0, 0 */
#define LTDG_ANSWERS_ON  0x7102144060ull                       /* list of answers, 1, 1 */
#define LTDG_PLAYER      0x710089a510ull                       /* the player's things; +0xc20: the money */
#define LTDG_ADD_MONEY   0x7101d6d404ull                       /* the player's things, how much */
#define LTDG_WINDOWS     0x71002427a0ull                       /* the window manager's turn, once per frame */
#define LTDG_LOCK        0x7102172ee0ull                       /* nothing listens to the buttons any more, windows neither */
#define LTDG_UNLOCK      0x7102172f20ull
#define LTDG_NOT_NOW     0x7101a74380ull                       /* asked before the player enters a building; always answers no */
#define LTDG_BAR_COUNTS  0x71020eed84ull                       /* money bar, the new sum */
#define LTDG_BAR_OPEN    0x71020eedbcull                       /* money bar, for how many frames */
#define LTDG_MII_LIST    0x71032cb268ull
#define LTDG_RESIDENTS   0x71032cb258ull
enum { LTDG_OPEN = 40, LTDG_CLOSE = 48 };                      /* in a screen's own function table */

typedef struct { uint64_t text; uint32_t length, style; uint64_t place, more[5]; } LtdMessage;    /* how the game passes a text */
enum { LTDS_NOTHING, LTDS_SAY, LTDS_ASK, LTDS_CHOOSE, LTDS_JOB };
/* one for the whole mod, however many of its files include this header */
#ifdef _WIN32
#define LTDS_SHARED __declspec(selectany)
#else
#define LTDS_SHARED __attribute__((weak, visibility("hidden")))
#endif
typedef struct {
    volatile int running, wanted, step, answer;
    int count, locked;
    char text[LTD_TEXT];
    uint16_t line[LTD_TEXT], button[4][100];
    LtdMessage message, label[4];
    void (*job)(LtdCtx *, void *);
    void *data;
    void (*scene)(void *);
    void *scene_data;
    LtdOrig windows, not_now;
    void (*each[8])(LtdCtx *);
    int jobs;
} LtdsState;
LTDS_SHARED const LtdApi *ltd_scene_api = 0;
LTDS_SHARED LtdsState ltds = {0};

static uint64_t ltd_ask_game(LtdCtx *c, uint64_t function, uint64_t a, uint64_t b, uint64_t d, uint64_t e, uint64_t f) {
    LtdCtx saved = *c;
    c->x[0] = a; c->x[1] = b; c->x[2] = d; c->x[3] = e; c->x[4] = f;
    ltd_scene_api->call(c, function);
    uint64_t result = c->x[0];
    *c = saved;
    return result;
}
static uint32_t ltd_hash(const char *text) {                   /* the hash of a name, as the game makes it (murmur3) */
    uint32_t h = 0, k; size_t n = strlen(text), i = 0;
    for (; i + 4 <= n; i += 4) { memcpy(&k, text + i, 4); k *= 0xcc9e2d51; k = k << 15 | k >> 17; h ^= k * 0x1b873593; h = h << 13 | h >> 19; h = h * 5 + 0xe6546b64; }
    if (n & 3) { k = 0; memcpy(&k, text + i, n & 3); k *= 0xcc9e2d51; k = k << 15 | k >> 17; h ^= k * 0x1b873593; }
    h ^= (uint32_t)n; h ^= h >> 16; h *= 0x85ebca6b; h ^= h >> 13; h *= 0xc2b2ae35;
    return h ^ h >> 16;
}
static uint64_t ltd_screen(LtdCtx *c, const char *name) {      /* one of the game's screens (RSDB/UIScreen has their names) */
    return ltd_ask_game(c, LTDG_SCREEN, ltd_read64(LTDG_SCREENS), ltd_hash(name), 0, 0, 0);
}
static int ltd_screen_shown(LtdCtx *c, const char *name) {     /* is it open, or opening or closing right now? */
    uint64_t screen = ltd_screen(c, name);
    return screen && !(ltd_ask_game(c, LTDG_IS_CLOSED, screen, 0, 0, 0, 0) & 1);
}
static int ltd_every_frame(void (*job)(LtdCtx *c)) {           /* up to 8 of them; call it in tomo_mod_init */
    if (ltds.jobs == 8) return 0;
    ltds.each[ltds.jobs++] = job;
    return 1;
}
static void ltd_screen_open(LtdCtx *c, uint64_t screen) { ltd_ask_game(c, ltd_read64(ltd_read64(screen) + LTDG_OPEN), screen, 1, 0, 0, 0); }
static void ltd_screen_close(LtdCtx *c, uint64_t screen) { ltd_ask_game(c, ltd_read64(ltd_read64(screen) + LTDG_CLOSE), screen, 0xffffffffu, 0, 0, 0); }

static uint64_t ltd_message(LtdMessage *m, uint16_t *out, int size, const char *s) {      /* UTF-8 to the game's text */
    int n = 0;
    while (*s && n < size - 2) {
        uint32_t ch = (uint8_t)*s++;
        int more = ch < 0x80 ? 0 : ch < 0xE0 ? 1 : ch < 0xF0 ? 2 : 3;
        if (more) ch &= 0x3F >> more;
        while (more-- && *s) ch = ch << 6 | ((uint8_t)*s++ & 0x3F);
        if (ch > 0xFFFF) { out[n++] = (uint16_t)(0xD7C0 + (ch >> 10)); ch = 0xDC00 | (ch & 0x3FF); }
        out[n++] = (uint16_t)ch;
    }
    out[n] = 0;
    memset(m, 0, sizeof *m);
    m->text = (uint64_t)(uintptr_t)out; m->length = (uint32_t)n; m->place = (uint64_t)-1;
    return (uint64_t)(uintptr_t)m;
}

/* ---- on the game's thread, once per frame ---- */
/* Between two windows nothing listens to the player: a button that is still held down would enter the next building. */
static void ltds_lock(LtdCtx *c, int on) {
    if (ltds.locked == on) return;
    ltds.locked = on;
    ltd_ask_game(c, on ? LTDG_LOCK : LTDG_UNLOCK, 0, 0, 0, 0, 0);
}
static void ltds_frame(LtdCtx *c) {
    int kind = ltds.wanted;
    if (kind == LTDS_NOTHING) return;
    if (kind == LTDS_JOB) { ltds.job(c, ltds.data); ltds.wanted = LTDS_NOTHING; return; }
    uint64_t s = ltd_screen(c, kind == LTDS_CHOOSE ? "TalkChoice" : "Dialog");
    if (!s) return;
    if (!ltds.step) {
        if (!(ltd_ask_game(c, LTDG_IS_CLOSED, s, 0, 0, 0, 0) & 1)) return;          /* the last window is still closing */
        for (int i = 0; i < ltds.count; i++) ltd_message(&ltds.label[i], ltds.button[i], 100, (const char *)ltds.data + 100 * i);
        if (kind == LTDS_CHOOSE) {
            ltd_ask_game(c, LTDG_ANSWERS, s, (uint64_t)ltds.count, 0, 0, 0);
            for (int i = 0; i < ltds.count; i++) ltd_ask_game(c, LTDG_ANSWER, s, (uint64_t)i, (uint64_t)(uintptr_t)&ltds.label[i], 0, 0);
            ltd_ask_game(c, LTDG_ANSWERS_ON, s, 1, 1, 0, 0);
        } else {
            if (kind == LTDS_ASK) ltd_ask_game(c, LTDG_TWO_BUTTONS, s, (uint64_t)(uintptr_t)&ltds.label[0], (uint64_t)(uintptr_t)&ltds.label[1], 0, 0);
            else ltd_ask_game(c, LTDG_ONE_BUTTON, s, 0, 0, 0, 0);
            ltd_ask_game(c, LTDG_MESSAGE, s, ltd_message(&ltds.message, ltds.line, LTD_TEXT, ltds.text), 0, 0, 0);
        }
        ltds_lock(c, 0);
        ltd_screen_open(c, s);
        ltds.step = 1;
        return;
    }
    int answer = -1;
    if (kind == LTDS_CHOOSE) { for (int i = 0; i < ltds.count; i++) if (ltd_ask_game(c, LTDG_CHOSEN, s, (uint64_t)i, 0, 0, 0) & 1) answer = i; }
    else if (ltd_ask_game(c, LTDG_IS_OPEN, s, 0, 0, 0, 0) & 1) {
        if (ltd_ask_game(c, LTDG_PRESSED, s, 2, 0, 0, 0) & 1) answer = 0;
        else if (kind == LTDS_ASK && ltd_ask_game(c, LTDG_PRESSED, s, 1, 0, 0, 0) & 1) answer = 1;
    }
    if (answer < 0) return;
    ltd_screen_close(c, s);
    ltds_lock(c, 1);
    ltds.answer = answer;
    ltds.step = 0;
    ltds.wanted = LTDS_NOTHING;
}
static void ltds_tick(LtdCtx *c, void *user) {
    (void)user;
    ltds.windows(c);
    ltds_frame(c);
    for (int i = 0; i < ltds.jobs; i++) ltds.each[i](c);
}

/* A list of answers does not keep the island quiet: the same button would enter the building behind it. */
static void ltds_not_now(LtdCtx *c, void *user) { (void)user; ltds.not_now(c); if (ltds.running) c->x[0] = 1; }

/* ---- in a scene ---- */
static int ltds_want(int kind) {
    ltds.answer = -1; ltds.step = 0;
    __sync_synchronize();
    ltds.wanted = kind;
    while (ltds.wanted != LTDS_NOTHING) Sleep(5);
    __sync_synchronize();
    return ltds.answer;
}
static void ltd_on_game(void (*job)(LtdCtx *c, void *data), void *data) { ltds.job = job; ltds.data = data; ltds_want(LTDS_JOB); }
static void ltd_wait(int ms) { Sleep((unsigned long)ms); }

/* As much of a text as fits in one window (the game breaks the lines). Returns where the next window starts, 0 at the end. */
static const char *ltds_page(char *out, const char *s) {
    int n = 0, letters = 0, word = 0, lines = 1, space = -1; const char *after = 0;
    while (*s && n < LTD_TEXT - 4) {
        if (*s == '\n' && lines == LTD_LINES) { out[n] = 0; return s[1] ? s + 1 : 0; }
        if (*s == '\n') { lines++; letters = word = 0; space = -1; out[n++] = *s++; continue; }
        if (letters >= LTD_LINE && space >= 0) {
            if (lines++ == LTD_LINES) { out[space] = 0; return after; }
            letters = word; space = -1;
        }
        if (*s == ' ') { space = n; after = s + 1; word = -1; }
        if (((uint8_t)*s & 0xC0) != 0x80) { letters++; word++; }
        out[n++] = *s++;
    }
    out[n] = 0;
    return 0;
}
static char *ltds_room(void) { static char text[4 * LTD_TEXT]; return text; }
static void ltds_say(const char *s) { ltds.count = 0; while ((s = ltds_page(ltds.text, s)) != 0) ltds_want(LTDS_SAY); ltds_want(LTDS_SAY); }

/* A window with OK. Like printf: %s, %d, and %% for a percent sign. */
#define ltd_say(...) (ltd_scene_api->format(ltds_room(), 4 * LTD_TEXT, __VA_ARGS__), ltds_say(ltds_room()))

/* A window with two buttons: 0 = the first (B does the same), 1 = the second. */
static int ltd_ask(const char *question, const char *first, const char *second) {
    static char button[2][100];
    const char *s = question;
    ltds.count = 0;
    while ((s = ltds_page(ltds.text, s)) != 0) ltds_want(LTDS_SAY);
    ltd_scene_api->format(button[0], 100, "%s", first); ltd_scene_api->format(button[1], 100, "%s", second);
    ltds.count = 2; ltds.data = button;
    return ltds_want(LTDS_ASK);
}
/* One of up to 200 answers, 4 at a time (then 3 and "More..."). Returns its number, from 0. */
static int ltd_choose(const char *const *answers, int count) {
    static char button[4][100];
    ltds.data = button;
    for (int first = 0;;) {
        int here = count <= 4 ? count : count - first < 3 ? count - first : 3;
        for (int i = 0; i < here; i++) ltd_scene_api->format(button[i], 100, "%s", answers[first + i]);
        if (count > 4) ltd_scene_api->format(button[here], 100, "More...");
        ltds.count = here + (count > 4);
        int answer = ltds_want(LTDS_CHOOSE);
        if (answer < here) return first + answer;
        first = first + here < count ? first + here : 0;
    }
}

static void ltds_money(LtdCtx *c, void *data) {
    uint64_t player = ltd_ask_game(c, LTDG_PLAYER, 0, 0, 0, 0, 0), sum = player + 0xc20, bar = ltd_screen(c, "MoneyBottom");
    int *amount = (int *)data;
    if (amount[0]) ltd_ask_game(c, LTDG_ADD_MONEY, player, (uint32_t)amount[0], 0, 0, 0);
    amount[1] = (int)ltd_read32(ltd_ask_game(c, ltd_read64(ltd_read64(sum) + 32), sum, 0, 0, 0, 0));
    if (amount[0] && bar) { ltd_ask_game(c, LTDG_BAR_COUNTS, bar, (uint32_t)amount[1], 0, 0, 0); ltd_ask_game(c, LTDG_BAR_OPEN, bar, 60, 0, 0, 0); }
}
/* Gives the player money, or takes it (less than 0; never below nothing), in cents. Returns what there is then: ltd_money(0) only looks. */
static int ltd_money(int cents) { int amount[2] = {cents, 0}; ltd_on_game(ltds_money, amount); return amount[1]; }

typedef struct { LtdMii *list; int most, count; } LtdsMiis;
static void ltds_miis(LtdCtx *c, void *data) {
    LtdsMiis *m = (LtdsMiis *)data;
    uint64_t all = ltd_read64(ltd_read64(ltd_read64(LTDG_RESIDENTS)) + 0x19a8d8);
    (void)c;
    for (int i = 0; all && i < 70 && m->count < m->most; i++) {
        uint64_t object = ltd_read64(all + 0x28 + 8 * (uint64_t)i), mii = object + 0x400;
        if (!object) continue;
        int32_t place = (int32_t)ltd_read32(mii + 4);
        uint64_t list = ltd_read64(ltd_read64(LTDG_MII_LIST)), item = ltd_read64(list + 8) + 16 * (uint64_t)(uint32_t)place;
        if (place < 0 || (uint32_t)place >= ltd_read32(list) || ltd_read32(item + 4) != ltd_read32(mii)) continue;
        uint64_t body = ltd_read64(item + 8);
        int32_t to_data = body ? (int32_t)ltd_read32(body + 0x88) : 0;
        if (!to_data) continue;
        const uint16_t *name = (const uint16_t *)(uintptr_t)(body + 0x88 + (uint64_t)(int64_t)to_data + 0x3c);
        LtdMii *r = &m->list[m->count];
        int n = 0;
        for (int k = 0; k < 32 && name[k] && n < 95; k++) {
            uint32_t ch = name[k];
            if ((ch & 0xFC00) == 0xD800 && (name[k + 1] & 0xFC00) == 0xDC00) ch = 0x10000 + ((ch & 0x3FF) << 10) + (name[++k] & 0x3FF);
            if (ch < 0x80) r->name[n++] = (char)ch;
            else if (ch < 0x800) { r->name[n++] = (char)(0xC0 | ch >> 6); r->name[n++] = (char)(0x80 | (ch & 0x3F)); }
            else if (ch < 0x10000) { r->name[n++] = (char)(0xE0 | ch >> 12); r->name[n++] = (char)(0x80 | (ch >> 6 & 0x3F)); r->name[n++] = (char)(0x80 | (ch & 0x3F)); }
            else { r->name[n++] = (char)(0xF0 | ch >> 18); r->name[n++] = (char)(0x80 | (ch >> 12 & 0x3F)); r->name[n++] = (char)(0x80 | (ch >> 6 & 0x3F)); r->name[n++] = (char)(0x80 | (ch & 0x3F)); }
        }
        r->name[n] = 0; r->number = i; r->mii = mii;
        if (n) m->count++;
    }
}
/* The island's residents. Returns how many. */
static int ltd_miis(LtdMii *list, int most) { LtdsMiis m = {list, most, 0}; ltd_on_game(ltds_miis, &m); return m.count; }

/* ---- starting ---- */
static void ltds_begin(LtdCtx *c, void *unused) { (void)unused; ltds_lock(c, 1); }
static void ltds_end(LtdCtx *c, void *unused) { (void)unused; ltds_lock(c, 0); }
static void ltds_play(void) {
    ltd_on_game(ltds_begin, 0);
    ltds.scene(ltds.scene_data);
    ltd_wait(250);
    ltd_on_game(ltds_end, 0);
    ltds.running = 0;
}
#ifdef _WIN32
static unsigned long __stdcall ltds_thread(void *unused) { (void)unused; ltds_play(); return 0; }
#else
static void *ltds_thread(void *unused) { (void)unused; ltds_play(); return 0; }
#endif
/* Starts a scene. The island does not listen to the player until it is over. 0 = another scene is still running. */
static int ltd_scene(void (*scene)(void *data), void *data) {
    if (!ltd_scene_api || !__sync_bool_compare_and_swap(&ltds.running, 0, 1)) return 0;
    ltds.scene = scene; ltds.scene_data = data;
#ifdef _WIN32
    void *thread = CreateThread(0, 0, ltds_thread, 0, 0, 0);
    if (thread) { CloseHandle(thread); return 1; }
#else
    pthread_t thread;
    if (!pthread_create(&thread, 0, ltds_thread, 0)) { pthread_detach(thread); return 1; }
#endif
    ltds.running = 0;
    return 0;
}
static int ltd_scene_init(const LtdApi *api) {
    ltd_scene_api = api;
    if (strcmp(api->game_version, "1.0.0") != 0) { ltd_scene_api = 0; return 0; }
    return api->hook(LTDG_WINDOWS, ltds_tick, 0, &ltds.windows) && api->hook(LTDG_NOT_NOW, ltds_not_now, 0, &ltds.not_now);
}
#endif
