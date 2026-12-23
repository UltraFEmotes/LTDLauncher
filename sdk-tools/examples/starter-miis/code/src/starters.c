/* LTDSDK example code mod: your own Miis on "Which Mii do you want to start with?". Game 1.0.0.
 *
 * settings.txt names Mii files of the miis folder: `first` and `second` change the look of the game's own two, every `add` is one
 * more Mii next to them (up to 6). The buttons are copies in the menu's layout (recipe.json, "layout clone").
 *
 * The game's page has room for two Miis: two slots with a Mii each, two pictures, two buttons. For more, this makes more of the
 * game's own page objects on the same screen, each for two of our buttons. That code looks its buttons up by their numbers, so
 * ours carry the game's numbers while it runs for one of our pages. */
#include "ltdmod.h"

#define PAGES_NEW      0x7101b1a524ull   /* x0 = the editor's pages (+8 this one), x1 = the heap, x2 = the screen */
#define PAGE_NEW       0x7101b102c4ull   /* x0 = room for a page, x1 = the screen */
#define PAGE_END       0x7101b105c0ull
#define PAGE_DELETE    0x7101b10618ull
#define PAGE_OPEN      0x7101b10968ull   /* the cursor starts on the first Mii again, then as PAGE_SHOW */
#define PAGE_SHOW      0x7101b1063cull
#define PAGE_HIDE      0x7101b106fcull
#define PAGE_FILL      0x7101b10770ull   /* makes the Miis that are not there yet */
#define PAGE_EMPTY     0x7101b10844ull
#define PAGE_FRAME     0x7101b10974ull
#define PAGE_ON        0x7101b10a34ull   /* page, button: the cursor is on it */
#define DEFAULT_LOOK   0x7101bddcc0ull   /* x0 = where to, x1 = 1 the first, 0 the second */
#define PUT_TONE       0x7101bddc20ull   /* the player's default skin tone goes on a look */
#define SLOT_TONE      0x7101b2d01cull   /* x0 = a page's slot, x1 = the skin tone just picked in the box */
#define EDITOR_START   0x7101b32080ull   /* x0 = what the editor starts with (+0x2c the look), x1 = 0 the first, 1 the second */
#define MAKE_ROOM      0x71001e4c20ull   /* size, heap, alignment */
#define FIND_BUTTON    0x7100864e8cull   /* screen, name, part */
#define FIND_PANE      0x710231595cull   /* layout, path */
#define POINT_AT       0x710231e644ull   /* screen, number, 0 */
#define POINT_NOW      0x71008a8cf8ull   /* screen, number */
#define WAS_PRESSED    0x710215b888ull   /* screen, number */

enum { LOOK = 152, LOOK_ID = 16,                              /* a look: the Mii's own number first, which stays the new Mii's */
       GAMES = 2, MOST = 6, PAGES = MOST / 2, PAGE_SIZE = 0x18b8, SLOT_1 = 0x30, SLOT_2 = 0xd8, SLOT_LOOK = 0x10, START_LOOK = 0x2c,
       BUTTON = 10011, MINE = 31100, AWAY = 31190 };

static const LtdApi *api;
static uint8_t looks[GAMES + MOST][LOOK];                    /* the game's two, then the added ones */
static int changed[GAMES], added;
static uint64_t page, screen, more[PAGES], buttons[GAMES + MOST];
static int picked = -1, last_on = -1;
static char file[1 << 16];
static LtdOrig orig_pages, orig_end, orig_open, orig_show, orig_hide, orig_fill, orig_empty, orig_frame, orig_on, orig_look, orig_start, orig_pressed, orig_tone;

/* ---- settings.txt and the Mii files ---- */
static int hex(int c) { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1; }

static int read_look(uint8_t *to, const char *name) {
    static const char key[] = "\"881ca27a\"";                 /* the look's name in the save, and in a .ltdmii */
    char path[200];
    api->format(path, sizeof path, "miis/%s", name);
    int n = ltd_read_mod_file(api, path, file, sizeof file);
    if (n < 0) { api->log("[Starters] there is no %s", path); return 0; }
    if (file[0] == '{') {
        const char *s = strstr(file, key);
        s = s ? strchr(s + sizeof key - 1, '"') : 0;
        for (int i = 0; s && i < LOOK; i++) {
            int a = hex(s[1 + 2 * i]), b = a < 0 ? -1 : hex(s[2 + 2 * i]);
            if (b < 0) s = 0;
            else to[i] = (uint8_t)(a << 4 | b);
        }
        if (s && s[1 + 2 * LOOK] == '"') return 1;
    } else if (n >= 9 + LOOK && file[0] >= 1 && file[0] <= 3) {   /* .ltd; versions 1 and 2 have one byte more before the size */
        int at = file[0] < 3 ? 5 : 4;
        uint32_t size;
        memcpy(&size, file + at, 4);
        if (size == LOOK) { memcpy(to, file + at + 4, LOOK); return 1; }
    }
    api->log("[Starters] %s is not a Mii file", path);
    return 0;
}

static void read_settings(void) {
    static char text[8192];
    char *t = text;
    if (ltd_read_mod_file(api, "settings.txt", text, sizeof text) < 0) return;
    if (!strncmp(t, "\xEF\xBB\xBF", 3)) t += 3;
    for (int number = 1; *t; number++) {
        char *newline = strchr(t, '\n'), *end = newline ? newline : t + strlen(t), *next = newline ? newline + 1 : end, *e = t, *name;
        while (e < end && *e != '#') e++;
        while (e > t && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\r')) e--;
        while (t < e && (*t == ' ' || *t == '\t')) t++;
        if (t < e) {
            *e = 0;
            name = strchr(t, ':');
            int which = !name ? -1 : !strncmp(t, "first", 5) ? 0 : !strncmp(t, "second", 6) ? 1 : !strncmp(t, "add", 3) && added < MOST ? GAMES + added : -1;
            if (name) do name++; while (*name == ' ' || *name == '\t');
            if (which < 0 || !read_look(looks[which], name)) api->log("[Starters] settings.txt, line %d is not used", number);
            else if (which < GAMES) changed[which] = 1;
            else added++;
        }
        t = next;
    }
}

/* ---- buttons ---- */
static uint64_t at(const void *p) { return (uint64_t)(uintptr_t)p; }

static uint64_t call(LtdCtx *c, uint64_t function, uint64_t a, uint64_t b, uint64_t d) {
    c->x[0] = a; c->x[1] = b; c->x[2] = d;
    api->call(c, function);
    return c->x[0];
}

static void number(int i, int n) { if (buttons[i]) ltd_write32(buttons[i] + 0x44, (uint32_t)n); }

/* page k of ours gets the game's two numbers, or everything its own again */
static void numbers_for(int k, int on) {
    for (int i = 0; i < 2; i++) {
        number(i, on ? AWAY + i : BUTTON + i);
        number(GAMES + 2 * k + i, on ? BUTTON + i : MINE + 2 * k + i);
    }
}

static void on_ours(LtdCtx *c, LtdOrig function) {
    for (int k = 0; k < PAGES; k++) {
        if (!more[k]) continue;
        numbers_for(k, 1);
        c->x[0] = more[k];
        function(c);
        numbers_for(k, 0);
    }
}

static uint64_t pane(LtdCtx *c, int i) {
    char path[40];
    api->format(path, sizeof path, "L_MiiBase_00/L_BtnBase_%02d", i);
    return call(c, FIND_PANE, ltd_read64(screen + 0x28), at(path), 0);
}

/* up to 4 in one row, more in two */
static void place(LtdCtx *c) {
    int all = GAMES + added, rows = all > 4 ? 2 : 1, row = (all + rows - 1) / rows;
    for (int i = 0; i < all; i++) {
        uint64_t p = pane(c, i);
        int line = i / row, here = line ? all - row : row;
        if (!p) continue;
        ltd_writef(p + 0x30, (rows > 1 ? 380.0f : 420.0f) * ((float)(i % row) - 0.5f * (float)(here - 1)));
        ltd_writef(p + 0x34, rows > 1 ? line ? -136.0f : 214.0f : 54.0f);
        ltd_writef(p + 0x48, rows > 1 ? 0.8f : 1.0f);
        ltd_writef(p + 0x4c, rows > 1 ? 0.8f : 1.0f);
        ltd_write8(p + 0x58, ltd_read8(p + 0x58) | 0x11);         /* shown; work its place out again */
    }
}

/* ---- the page ---- */
static void on_pages(LtdCtx *c, void *user) {
    static char name[MOST][16];
    static const char *names[MOST];
    uint64_t pages = c->x[0], heap = c->x[1], where = c->x[2];
    (void)user;
    page = 0;                                                  /* (the pages of an editor that was closed are gone with its heap) */
    memset(more, 0, sizeof more);
    memset(buttons, 0, sizeof buttons);
    orig_pages(c);
    uint64_t result = c->x[0], made = ltd_read64(pages + 8);
    static const char *games[GAMES] = {"L_BtnBase_00", "L_BtnBase_01"};
    for (int i = 0; i < GAMES + added; i++) {
        if (i >= GAMES) { api->format(name[i - GAMES], sizeof name[0], "L_BtnBase_%02d", i); names[i - GAMES] = name[i - GAMES]; }
        buttons[i] = call(c, FIND_BUTTON, where, at(i < GAMES ? &games[i] : &names[i - GAMES]), ltd_read64(made + 0x10));
        if (!buttons[i]) api->log("[Starters] the menu has no button %d", i);
        if (i >= GAMES) number(i, MINE + i - GAMES);
    }
    screen = where;
    for (int k = 0; 2 * k < added; k++) {
        uint64_t room = call(c, MAKE_ROOM, PAGE_SIZE, heap, 8);
        if (!room) break;
        /* it takes the game's two buttons by name and numbers them; ours get those numbers afterwards */
        call(c, PAGE_NEW, room, where, 0);
        more[k] = room;
    }
    page = made;
    c->x[0] = result;
}

static void on_end(LtdCtx *c, void *user) {
    uint64_t which = c->x[0];
    (void)user;
    orig_end(c);
    if (!page || which != page) return;
    uint64_t result = c->x[0];
    page = 0;
    for (int k = 0; k < PAGES; k++) if (more[k]) { call(c, PAGE_DELETE, more[k], 0, 0); more[k] = 0; }
    c->x[0] = result;
}

static void on_open(LtdCtx *c, void *user) { (void)user; if (c->x[0] == page) last_on = -1; orig_open(c); }

static void on_show(LtdCtx *c, void *user) {
    uint64_t which = c->x[0];
    (void)user;
    if (page && which == page && added) {
        on_ours(c, orig_show);
        place(c);
        c->x[0] = which;
    }
    orig_show(c);
    if (!page || which != page || last_on < 0) return;
    call(c, POINT_AT, screen, (uint64_t)(MINE + last_on), 0);
    call(c, POINT_NOW, screen, (uint64_t)(MINE + last_on), 0);
}

static void on_hide(LtdCtx *c, void *user) {
    uint64_t which = c->x[0];
    (void)user;
    orig_hide(c);
    for (int i = GAMES; page && which == page && i < GAMES + added; i++) {
        uint64_t p = pane(c, i);
        if (p) ltd_write8(p + 0x58, ltd_read8(p + 0x58) & 0xfe);
    }
}

static void on_each(LtdCtx *c, LtdOrig function) {
    uint64_t which = c->x[0];
    function(c);
    if (page && which == page) on_ours(c, function);
}
static void on_fill(LtdCtx *c, void *user) { (void)user; on_each(c, orig_fill); }
static void on_empty(LtdCtx *c, void *user) { (void)user; on_each(c, orig_empty); }
static void on_frame(LtdCtx *c, void *user) { (void)user; on_each(c, orig_frame); }

static void on_on(LtdCtx *c, void *user) {
    int n = (int)ltd_read32(c->x[1] + 0x44);
    (void)user;
    if (n >= MINE && n < MINE + added) last_on = n - MINE;
    else if (n >= BUTTON && n < BUTTON + GAMES) last_on = -1;
    orig_on(c);
}

/* ---- the looks ---- */
static void put_look(uint64_t to, int i) { memcpy((void *)(uintptr_t)(to + LOOK_ID), looks[i] + LOOK_ID, LOOK - LOOK_ID); }

/* every starter has the skin tone picked on this screen, as the game's own two; the file's is not used */
static void starter(LtdCtx *c, uint64_t to, int i) { put_look(to, i); call(c, PUT_TONE, to, 0, 0); }

static void on_look(LtdCtx *c, void *user) {
    uint64_t to = c->x[0];
    (void)user;
    orig_look(c);
    if (!page) return;
    for (int i = 0; i < 2; i++) {
        uint64_t slot = i ? SLOT_2 : SLOT_1;
        if (to == page + slot && changed[i]) starter(c, to, i);
        for (int k = 0; k < PAGES; k++) if (more[k] && to == more[k] + slot && 2 * k + i < added) starter(c, to, GAMES + 2 * k + i);
    }
}

/* a skin tone picked in the box: the game puts it on its own two, this on ours too */
static void on_tone(LtdCtx *c, void *user) {
    uint64_t slot = c->x[0], tone = c->x[1];
    (void)user;
    orig_tone(c);
    if (!page || (slot != page + SLOT_1 - SLOT_LOOK && slot != page + SLOT_2 - SLOT_LOOK)) return;
    for (int k = 0; k < PAGES; k++) {
        uint64_t ours = more[k] ? more[k] + (slot - page) : 0;
        if (ours && ltd_read64(ours + 8)) call(c, SLOT_TONE, ours, tone, 0);
    }
}

/* the game asks whether its first button was pressed: one of ours counts as that */
static void on_pressed(LtdCtx *c, void *user) {
    uint64_t where = c->x[0];
    int first = page && where == screen && (uint32_t)c->x[1] == BUTTON;
    (void)user;
    if (first) picked = -1;
    orig_pressed(c);
    for (int i = 0; first && i < added && !(c->x[0] & 1); i++) {
        c->x[0] = where;
        c->x[1] = (uint64_t)(MINE + i);
        orig_pressed(c);
        if (c->x[0] & 1) picked = i;
    }
}

static void on_start(LtdCtx *c, void *user) {
    uint64_t to = c->x[0], result;
    uint32_t which = (uint32_t)c->x[1];
    (void)user;
    orig_start(c);
    result = c->x[0];
    int i = picked >= 0 ? GAMES + picked : which < GAMES && changed[which] ? (int)which : -1;
    if (i >= 0) {
        uint64_t from = i < GAMES ? page : more[(i - GAMES) / 2], shown = from ? from + (i & 1 ? SLOT_2 : SLOT_1) : 0;
        /* as the screen shows it; the editor also starts once before the screen has any Mii */
        if (shown && ltd_read64(shown - 8)) memcpy((void *)(uintptr_t)(to + START_LOOK + LOOK_ID), (void *)(uintptr_t)(shown + LOOK_ID), LOOK - LOOK_ID);
        else starter(c, to + START_LOOK, i);
    }
    picked = -1;
    c->x[0] = result;
}

LTD_EXPORT int tomo_mod_init(const LtdApi *a) {
    api = a;
    if (strcmp(a->game_version, "1.0.0") != 0) { a->log("[Starters] made for game 1.0.0"); return 0; }
    read_settings();
    a->log("[Starters] %d of the game's Miis changed, %d added", changed[0] + changed[1], added);
    const struct { uint64_t function; LtdHook hook; LtdOrig *orig; } all[] = {
        {PAGES_NEW, on_pages, &orig_pages}, {PAGE_END, on_end, &orig_end}, {PAGE_OPEN, on_open, &orig_open}, {PAGE_SHOW, on_show, &orig_show},
        {PAGE_HIDE, on_hide, &orig_hide}, {PAGE_FILL, on_fill, &orig_fill}, {PAGE_EMPTY, on_empty, &orig_empty}, {PAGE_FRAME, on_frame, &orig_frame},
        {PAGE_ON, on_on, &orig_on}, {DEFAULT_LOOK, on_look, &orig_look}, {WAS_PRESSED, on_pressed, &orig_pressed}, {SLOT_TONE, on_tone, &orig_tone}, {EDITOR_START, on_start, &orig_start}};
    for (unsigned i = 0; i < sizeof all / sizeof *all; i++)
        if (!a->hook(all[i].function, all[i].hook, 0, all[i].orig)) { a->log("[Starters] could not start (%u)", i); return 0; }
    return 1;
}
