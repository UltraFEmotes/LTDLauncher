/* ltdevents.h - when something happens on the island, run a function of yours (game 1.0.0).
 *
 *   static void wedding(const LtdEvent *e) { ltd_say("%s and %s are married!", e->mii.name, e->other.name); }
 *
 *   in tomo_mod_init:   ltd_events_init(api);  ltd_on(LTD_MARRY, wedding);
 *
 * Your function is a scene, see ltdscene.h: it may open windows and wait. It starts when the player is on the island and no window is
 * open; if a lot happens at once, one after the other. Without a window, the player does not notice it. */
#ifndef LTDEVENTS_H
#define LTDEVENTS_H
#include "ltdscene.h"

enum {
    LTD_NEW_DAY = 1,         /* the first visit of a day, or midnight while playing (no Mii) */
    LTD_MOVES_IN, LTD_MOVES_OUT,
    LTD_WAKES_UP, LTD_FALLS_ASLEEP,
    LTD_LEVEL_UP,            /* number: the new level */
    LTD_BIRTHDAY,            /* once a year for every Mii that has one */
    LTD_BECOME_FRIENDS, LTD_FALL_IN_LOVE, LTD_MARRY,             /* two Miis: mii and other */
    LTD_STOP_BEING_FRIENDS, LTD_BREAK_UP, LTD_DIVORCE,
    LTD_EVENT_KINDS
};
enum { LTD_STRANGERS = 1, LTD_KNOW, LTD_FRIENDS, LTD_EX_FRIENDS, LTD_LOVERS, LTD_EX_LOVERS, LTD_MARRIED, LTD_DIVORCED,
       LTD_PARENT_AND_CHILD, LTD_SIBLINGS, LTD_GRANDPARENT_AND_CHILD, LTD_RELATIVES };          /* what two Miis are to each other */
typedef struct { int kind; LtdMii mii, other; int number; } LtdEvent;

#define LTDG_SET_RELATION 0x7100987d74ull                      /* everything that changes a relationship: x0 the manager, x1 and x2 two slots, w3 what they are now */
#define LTDG_RELATIONS    0x71032cf200ull
#define LTDG_RELATION     0x7100051a5cull                      /* a Mii's relationships, a slot: what they are to each other */
#define LTDG_ASLEEP       0x7100356fd4ull                      /* a Mii's sleep: is it asleep? */
enum { LTDG_PART_RELATIONS = 120, LTDG_PART_DATA = 172, LTDG_PART_SLEEP = 320 };
enum { LTDG_MII_SLOT = 56, LTDG_MII_LEVEL = 2968, LTDG_MII_MONTH = 13120, LTDG_MII_DAY = 13208 };

typedef struct { LtdMii mii; int level, asleep, seen; } LtdeKnown;
typedef struct {
    int ready, handlers, known, turn, frames, relation_hook;
    struct { int kind; void (*job)(const LtdEvent *); } on[32];
    LtdeKnown list[70];
    struct { int kind, a, b, number; LtdMii mii, other; } queue[64];
    volatile int first, last;                                  /* what waits in the queue */
    LtdLock lock;
    LtdEvent now;
    int now_day;
    LtdOrig relation;
} LtdeState;
LTDS_SHARED LtdeState ltde = {0};

static int ltde_wanted(int kind) { for (int i = 0; i < ltde.handlers; i++) if (ltde.on[i].kind == kind) return 1; return 0; }
static void ltde_add(int kind, const LtdMii *mii, const LtdMii *other, int a, int b, int number) {
    if (!ltde_wanted(kind)) return;
    ltd_lock(&ltde.lock);
    if (ltde.last - ltde.first < 64) {
        int i = ltde.last % 64;
        ltde.queue[i].kind = kind; ltde.queue[i].a = a; ltde.queue[i].b = b; ltde.queue[i].number = number;
        memset(&ltde.queue[i].mii, 0, sizeof(LtdMii)); memset(&ltde.queue[i].other, 0, sizeof(LtdMii));
        if (mii) ltde.queue[i].mii = *mii;
        if (other) ltde.queue[i].other = *other;
        ltde.last++;
    }
    ltd_unlock(&ltde.lock);
}
/* ---- what a Mii is doing, on the game's thread ---- */
static uint64_t ltde_data(const LtdMii *m) { return ltds_part(ltds_body(m->mii), LTDG_PART_DATA); }
static int ltde_slot(const LtdMii *m) { uint64_t d = ltde_data(m); return d ? (int)ltd_read32(d + LTDG_MII_SLOT) : -1; }
static int ltde_level(LtdCtx *c, const LtdMii *m) {
    uint64_t d = ltde_data(m);
    if (!d) return 0;
    uint64_t value = ltd_ask_game(c, ltd_read64(ltd_read64(d + LTDG_MII_LEVEL) + 32), d + LTDG_MII_LEVEL, 0, 0, 0, 0);
    return value ? (int)ltd_read32(value) + 1 : 0;
}
static int ltde_asleep(LtdCtx *c, const LtdMii *m) {
    uint64_t part = ltds_part(m->mii - 0x400, LTDG_PART_SLEEP);
    return part ? (int)(ltd_ask_game(c, LTDG_ASLEEP, part, 0, 0, 0, 0) & 1) : 0;
}
static int ltde_relation(LtdCtx *c, const LtdMii *a, const LtdMii *b) {
    uint64_t part = ltds_part(ltds_body(a->mii), LTDG_PART_RELATIONS);
    uint32_t slot = (uint32_t)ltde_slot(b);
    if (!part || slot > 69) return 0;
    return (int)(uint32_t)ltd_ask_game(c, LTDG_RELATION, part, (uint64_t)(uintptr_t)&slot, 0, 0, 0);
}
static void ltde_relation_set(LtdCtx *c, void *user) {
    static const uint8_t kinds[] = {0, 0, 0, LTD_BECOME_FRIENDS, LTD_STOP_BEING_FRIENDS, LTD_FALL_IN_LOVE, LTD_BREAK_UP, LTD_MARRY, LTD_DIVORCE};
    uint32_t a = ltd_read32(c->x[1]), b = ltd_read32(c->x[2]), kind = (uint32_t)c->x[3];
    (void)user;
    ltde.relation(c);
    if (ltde.ready && kind < sizeof kinds && kinds[kind] && a < 70 && b < 70) ltde_add(kinds[kind], 0, 0, (int)a, (int)b, 0);
}
static int ltde_first_time(const char *who, const char *key, int day) {      /* today, for this event */
    char text[16];
    ltd_scene_api->format(text, sizeof text, "%d", day);
    if (!strcmp(ltd_remembered(who, key, ""), text)) return 0;
    ltd_remember(who, key, text);
    return 1;
}
static void ltde_birthday(LtdMii *m, int today, int month, int day) {
    uint64_t d = ltde_data(m);
    if (d && (int)ltd_read32(d + LTDG_MII_MONTH) == month && (int)ltd_read32(d + LTDG_MII_DAY) == day && ltde_first_time(m->id, "(birthday)", today)) ltde_add(LTD_BIRTHDAY, m, 0, -1, -1, 0);
}
static void ltde_look(LtdCtx *c) {                             /* who lives here? */
    static LtdMii here[70];
    LtdsMiis m = {here, 70, 0};
    ltds_miis(c, &m);
    if (!m.count && ltde.known) return;
    for (int i = 0; i < ltde.known; i++) ltde.list[i].seen = 0;
    int before = ltde.known;
    for (int k = 0; k < m.count; k++) {
        int i = 0;
        while (i < before && strcmp(ltde.list[i].mii.id, here[k].id)) i++;
        if (i == before) {
            if (ltde.known == 70) continue;
            i = ltde.known++;
            ltde.list[i].level = ltde_level(c, &here[k]); ltde.list[i].asleep = -1;
            if (ltde.ready) ltde_add(LTD_MOVES_IN, &here[k], 0, -1, -1, 0);
        }
        ltde.list[i].mii = here[k]; ltde.list[i].seen = 1;
    }
    for (int i = ltde.known - 1; i >= 0; i--) if (!ltde.list[i].seen) {
        if (ltde.ready) ltde_add(LTD_MOVES_OUT, &ltde.list[i].mii, 0, -1, -1, 0);
        ltde.list[i] = ltde.list[--ltde.known];
    }
}
static void ltde_scene(void *unused) {
    (void)unused;
    for (int i = 0; i < ltde.handlers; i++) if (ltde.on[i].kind == ltde.now.kind) ltde.on[i].job(&ltde.now);
}
static void ltde_frame(LtdCtx *c) {
    if (!ltd_screen_shown(c, "Island")) { if (ltde.frames > 0) ltde.frames = 0; return; }
    if (++ltde.frames < 60) return;                            /* just came back to the island */
    if (ltde.frames % 60 == 0) {
        int today = ltd_today(), month = today / 100 % 100, day = today % 100;
        ltde_look(c);
        if (ltde.known) ltde.ready = 1;
        if (today != ltde.now_day && ltde.ready) {
            ltde.now_day = today;
            if (ltde_wanted(LTD_NEW_DAY) && ltde_first_time(0, "(day)", today)) ltde_add(LTD_NEW_DAY, 0, 0, -1, -1, today);
            if (ltde_wanted(LTD_BIRTHDAY)) for (int i = 0; i < ltde.known; i++) ltde_birthday(&ltde.list[i].mii, today, month, day);
        }
    } else if (ltde.known) {                                   /* one Mii each frame */
        LtdeKnown *k = &ltde.list[ltde.turn++ % ltde.known];
        if (ltds_body(k->mii.mii)) {
            int level = ltde_level(c, &k->mii), asleep = ltde_wanted(LTD_WAKES_UP) || ltde_wanted(LTD_FALLS_ASLEEP) ? ltde_asleep(c, &k->mii) : -1;
            if (level > k->level && k->level) ltde_add(LTD_LEVEL_UP, &k->mii, 0, -1, -1, level);
            if (k->asleep >= 0 && asleep >= 0 && asleep != k->asleep) ltde_add(asleep ? LTD_FALLS_ASLEEP : LTD_WAKES_UP, &k->mii, 0, -1, -1, 0);
            k->level = level; k->asleep = asleep;
        }
    }
    if (ltde.first == ltde.last || ltds.running || ltd_screen_shown(c, "Dialog") || ltd_screen_shown(c, "TalkChoice")) return;
    int i = ltde.first % 64, found = ltde.queue[i].a < 0 ? 2 : 0;
    ltde.now.kind = ltde.queue[i].kind; ltde.now.number = ltde.queue[i].number;
    ltde.now.mii = ltde.queue[i].mii; ltde.now.other = ltde.queue[i].other;
    for (int k = 0; ltde.queue[i].a >= 0 && k < ltde.known; k++) {
        int slot = ltde_slot(&ltde.list[k].mii);
        if (slot == ltde.queue[i].a) { ltde.now.mii = ltde.list[k].mii; found++; }
        else if (slot == ltde.queue[i].b) { ltde.now.other = ltde.list[k].mii; found++; }
    }
    if (found < 2 || ltds_start(ltde_scene, 0, 1)) { ltd_lock(&ltde.lock); ltde.first++; ltd_unlock(&ltde.lock); }
}

/* When this happens, run that. Up to 32 of them; call it in tomo_mod_init. */
static int ltd_on(int kind, void (*job)(const LtdEvent *event)) {
    if (kind < 1 || kind >= LTD_EVENT_KINDS || ltde.handlers == 32) return 0;
    if (kind >= LTD_BECOME_FRIENDS && !ltde.relation_hook) {
        if (!ltd_scene_api->hook(LTDG_SET_RELATION, ltde_relation_set, 0, &ltde.relation)) return 0;
        ltde.relation_hook = 1;
    }
    ltde.on[ltde.handlers].kind = kind; ltde.on[ltde.handlers].job = job; ltde.handlers++;
    return 1;
}
static int ltd_events_init(const LtdApi *api) { return ltd_scene_init(api) && ltd_every_frame(ltde_frame); }

/* ---- in a scene: about a Mii ---- */
typedef struct { const LtdMii *a, *b; int what, answer; } LtdeQuestion;
static void ltde_ask(LtdCtx *c, void *data) {
    LtdeQuestion *q = (LtdeQuestion *)data;
    if (!ltds_body(q->a->mii) || (q->b && !ltds_body(q->b->mii))) return;
    if (q->what == 0) q->answer = ltde_level(c, q->a);
    if (q->what == 1) q->answer = ltde_asleep(c, q->a);
    if (q->what == 2) q->answer = ltde_relation(c, q->a, q->b);
    if (q->what == 3) { uint64_t d = ltde_data(q->a); if (d) q->answer = (int)(ltd_read32(d + LTDG_MII_MONTH) * 100 + ltd_read32(d + LTDG_MII_DAY)); }
}
static int ltd_level(const LtdMii *mii) { LtdeQuestion q = {mii, 0, 0, 0}; ltd_on_game(ltde_ask, &q); return q.answer; }
static int ltd_asleep(const LtdMii *mii) { LtdeQuestion q = {mii, 0, 1, 0}; ltd_on_game(ltde_ask, &q); return q.answer; }
static int ltd_relation(const LtdMii *a, const LtdMii *b) { LtdeQuestion q = {a, b, 2, 0}; ltd_on_game(ltde_ask, &q); return q.answer; }      /* LTD_FRIENDS, ... */
static int ltd_birthday(const LtdMii *mii) { LtdeQuestion q = {mii, 0, 3, 0}; ltd_on_game(ltde_ask, &q); return q.answer; }      /* 1224 = December 24, 0 = none */
#endif