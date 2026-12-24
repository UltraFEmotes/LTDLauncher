/* The Mii editor.
 *
 *   The arrows go on where the game stops.
 *   Every part gets all the buttons: a mouth to the side, a turned nose, stretched ears.
 *   ZL: both sides, only the left, only the right.
 *   ZR, in the colour window: the game's 100 colours, a rainbow, all shades of the colour picked last, 100 hues in small steps. */
#include "parts.h"
#define FRAME        0x7101b031c4ull   /* x0 = the editor's screen, every frame */
#define STEP_UP      0x7101b34284ull   /* x0 = {look, part, property}: one more */
#define STEP_DOWN    0x7101b34348ull
#define STEP_UP_2    0x7101b34ca4ull   /* the same for what belongs to the eyes (highlight, lashes, lids): these count from a middle, and round and round */
#define STEP_DOWN_2  0x7101b34d14ull
#define AT_LOWEST    0x7101b341ecull   /* the same: is it at its limit? Then the button is grey */
#define AT_HIGHEST   0x7101b34238ull
#define AT_LOWEST_2  0x7101b34bccull
#define AT_HIGHEST_2 0x7101b34c38ull
#define HAS          0x7101b33f20ull   /* part, property: does this part have it? Then its buttons are there */
#define ROWS         0x7101b266ccull   /* lays out the buttons of a part */
#define ROWS_SIZE    0x634ull
#define GET          0x7101e69ab0ull   /* look, part, property */
#define RESET        0x7101b26614ull   /* the Reset button */
#define RESET_ALL    0x7101b351ecull   /* {look, part}: all numbers of this part get their normal value */
#define RESET_ALL_2  0x7101b36204ull
#define IS_NORMAL    0x7101b34a28ull   /* {look, part, property, its normal value}: when all are, Reset is grey */
#define SET          0x7101e69cf0ull   /* look, part, property, value */
#define COLOURS_OPEN 0x7101b1f004ull   /* x0 = the colour window: +0 the editor, +21 open */
#define COLOUR_PRESS 0x7101b20ac0ull   /* colour window, button */
#define PAINT        0x7101b1df5cull   /* &editor, button, &name of the material, colour */
#define CHIP_PAINTED 0x7101b1f7c8ull   /* right behind the call that paints the palette button; there x19 = the panel */
#define GRID_COLOUR  0x7101e6a8c0ull   /* which of the 100 colours is at this place */
#define SET_TEXT     0x71006eb968ull   /* screen, 0, text pane, label, 0 */
#define MESSAGE      0x71005ef6e4ull   /* a message by its label (x1) */

enum { CHIP = 14001, CHIP_2 = 14002, LOOK_AT = 7640,          /* the palette buttons, and where the editor has the look */
       FIRST = 20016, GRID = 100, ZL = 1 << 8, ZR = 1 << 9, PAGES = 4 };
static const LtdApi *api;
static LtdOrig frame, step_up, step_down, step_up_2, step_down_2, at_lowest, at_highest, at_lowest_2, at_highest_2, has, reset, reset_all, reset_all_2, is_normal, set, colours_open, colour_press, paint, message;
static int side, page, part_now = -1;                           /* what the player chose, and the part that is open */
static float hue;                                               /* for the shades: 0 to 360 */
static uint64_t panel;                                          /* +0 the editor, +8 the open part */
static uint64_t window;                                         /* the colour window */
static uint8_t grid[GRID][3]; static int grid_known;            /* the game's colours */
static uint64_t at(const void *p) { return (uint64_t)(uintptr_t)p; }

/* ---------------------------------------------------------------- past the limit */
typedef struct { uint64_t look; int part, prop; } What;
static What what(const LtdCtx *c) { return (What){ltd_read64(c->x[0]), (int)ltd_read32(c->x[0] + 8), (int)ltd_read32(c->x[0] + 12)}; }

/* which of our numbers do the buttons change now? 0: none */
static int ours(What *w, int *on) {
    if (!w->look || !can_move(w->part) || w->prop < SIZE || w->prop > HEIGHT) return 0;
    *on = has_sides(w->part) ? side : BOTH;
    return 1;
}
static int game_limit(LtdCtx *c, LtdOrig at_limit) {
    LtdCtx saved = *c;
    at_limit(c);
    int yes = (int)(c->x[0] & 1);
    *c = saved;
    return yes;
}
static int one_step(LtdCtx *c, int by, LtdOrig at_limit) {      /* 1: done here, 0: the game's own step */
    What w = what(c); int on, round = (int)(c->x[1] & 1);
    if (!ours(&w, &on)) return 0;
    int more = steps(extras_of(w.look), w.part, w.prop, on);
    if (!on && limit[w.part][w.prop - SIZE].at && (round || !at_limit || (more * by >= 0 && !game_limit(c, at_limit)))) return 0;
    if (w.part == MOUSTACHE && w.prop == TURN) return 0;        /* that is the game's own upside down */
    more += by;
    if (more >= -MOST && more <= MOST) extras_set(w.look, w.part, w.prop, on, more);
    return 1;
}
static int at_limit(LtdCtx *c, int by) {
    What w = what(c); int on;
    if (!ours(&w, &on)) return 0;
    int more = steps(extras_of(w.look), w.part, w.prop, on) + by;
    c->x[0] = more < -MOST || more > MOST;
    part_now = w.part;
    return 1;
}
static int of_eyes(const LtdCtx *c) { return what(c).part >= HIGHLIGHT; }
static void on_step_up(LtdCtx *c, void *u) { (void)u; if (!one_step(c, 1, of_eyes(c) ? 0 : at_highest)) step_up(c); }
static void on_step_down(LtdCtx *c, void *u) { (void)u; if (!one_step(c, -1, of_eyes(c) ? 0 : at_lowest)) step_down(c); }
static void on_step_up_2(LtdCtx *c, void *u) { (void)u; if (!one_step(c, 1, at_highest_2)) step_up_2(c); }
static void on_step_down_2(LtdCtx *c, void *u) { (void)u; if (!one_step(c, -1, at_lowest_2)) step_down_2(c); }
static void on_at_lowest(LtdCtx *c, void *u) { (void)u; if (!at_limit(c, -1)) at_lowest(c); }
static void on_at_highest(LtdCtx *c, void *u) { (void)u; if (!at_limit(c, 1)) at_highest(c); }
static void on_at_lowest_2(LtdCtx *c, void *u) { (void)u; if (!at_limit(c, -1)) at_lowest_2(c); }
static void on_at_highest_2(LtdCtx *c, void *u) { (void)u; if (!at_limit(c, 1)) at_highest_2(c); }

static void on_has(LtdCtx *c, void *u) {
    int part = (int)(uint32_t)c->x[0], prop = (int)(uint32_t)c->x[1];
    (void)u;
    if (c->x[30] - ROWS < ROWS_SIZE) part_now = part;           /* the buttons of this part are being laid out */
    has(c);
    if (prop >= SIZE && prop <= HEIGHT && can_move(part)) c->x[0] = 1;
}

static int resetting;                                           /* the game does the same when it opens some lists: only the button counts */
static void drop_all(const LtdCtx *c) {
    uint64_t look = ltd_read64(c->x[0]); int part = (int)ltd_read32(c->x[0] + 8);
    if (resetting && look && can_move(part)) for (int prop = SIZE; prop <= HEIGHT; prop++) extras_drop(look, part, prop, -1);
}
static void on_reset(LtdCtx *c, void *u) { (void)u; resetting = 1; reset(c); resetting = 0; }
static void on_reset_all(LtdCtx *c, void *u) { (void)u; drop_all(c); reset_all(c); }
static void on_reset_all_2(LtdCtx *c, void *u) { (void)u; drop_all(c); reset_all_2(c); }
static void on_is_normal(LtdCtx *c, void *u) {
    What w = what(c);
    (void)u;
    is_normal(c);
    const Extras *e = w.look && can_move(w.part) ? extras_of(w.look) : 0;
    if (e && (extra(e, w.part, w.prop, BOTH) || extra(e, w.part, w.prop, LEFT) || extra(e, w.part, w.prop, RIGHT))) c->x[0] = 0;
}

/* ---------------------------------------------------------------- the colour window */
static uint64_t ask(LtdCtx *c, uint64_t function, uint64_t a, uint64_t b, uint64_t d, uint64_t e) {
    LtdCtx saved = *c;
    c->x[0] = a; c->x[1] = b; c->x[2] = d; c->x[3] = e; c->x[4] = 0;
    api->call(c, function);
    uint64_t result = c->x[0];
    *c = saved;
    return result;
}
static void know_grid(LtdCtx *c) {
    if (grid_known) return;
    for (int i = 0; i < GRID; i++) {
        float v[3];
        common_colour(c, (int)(uint32_t)ask(c, GRID_COLOUR, (uint64_t)i, 0, 0, 0), v);
        for (int k = 0; k < 3; k++) grid[i][k] = (uint8_t)(v[k] * 255 + 0.5f);
    }
    grid_known = 1;
}
static int hsv(float h, float s, float v) {
    int rgb = 0;
    for (int i = 0; i < 3; i++) {
        float k = fmodf((float)(5 - 2 * i) + h / 60, 6), a = k < 4 - k ? k : 4 - k;
        a = a < 0 ? 0 : a > 1 ? 1 : a;
        rgb = rgb << 8 | (int)((v - v * s * a) * 255 + 0.5f);
    }
    return rgb;
}
static float hue_of(int rgb) {
    int r = rgb >> 16 & 255, g = rgb >> 8 & 255, b = rgb & 255, high = r > g ? r > b ? r : b : g > b ? g : b, low = r < g ? r < b ? r : b : g < b ? g : b;
    if (high == low) return hue;
    float d = (float)(high - low), h = high == r ? (float)(g - b) / d : high == g ? 2 + (float)(b - r) / d : 4 + (float)(r - g) / d;
    return (h < 0 ? h + 6 : h) * 60;
}
static int shown(int n) {                                       /* the colour at a place of the grid, 10 across and 10 down */
    int column = n % 10, row = n / 10;
    if (page == 1) return row < 5 ? hsv((float)column * 36, 0.2f * (float)(row + 1), 1) : hsv((float)column * 36, 1, 1 - 0.16f * (float)(row - 4));
    if (page == 2) return hsv(hue, (float)column / 9, 1 - (float)row / 10);
    if (page == 3) return hsv((float)n * 3.6f, 1, 1);
    return grid[n][0] << 16 | grid[n][1] << 8 | grid[n][2];
}
static int nearest(int rgb) {
    int best = 0, least = 1 << 30;
    for (int i = 0; i < GRID; i++) {
        int r = (rgb >> 16 & 255) - grid[i][0], g = (rgb >> 8 & 255) - grid[i][1], b = (rgb & 255) - grid[i][2], d = 3 * r * r + 6 * g * g + 2 * b * b;
        if (d < least) { least = d; best = i; }
    }
    return best;
}
static int chip_colour(int prop, int *rgb) {                    /* 0: the game's own */
    const Extras *e = extras_of(ltd_read64(panel) + LOOK_AT); int part = (int)ltd_read32(panel + 8);
    return e && colour_of(e, part, prop, has_sides(part) ? side : BOTH, rgb);
}
static void linear(float to[4], int rgb) { for (int i = 0; i < 3; i++) to[i] = to_linear((float)(rgb >> (16 - 8 * i) & 255) / 255); to[3] = 1; }
static void on_paint(LtdCtx *c, void *u) {                      /* the game paints a button: on our pages with our colour */
    int n = (int)(uint32_t)c->x[1] - FIRST, chip = n + FIRST, rgb;
    float to[4];
    (void)u;
    if (chip == CHIP || chip == CHIP_2) {
        if (c->x[30] == CHIP_PAINTED) panel = c->x[19];
        if (panel && chip_colour(chip == CHIP ? COLOUR : COLOUR_2, &rgb)) { linear(to, rgb); c->x[3] = at(to); }
    }
    if (page && n >= 0 && n < GRID) {
        linear(to, shown(n));
        c->x[3] = at(to);
    }
    paint(c);
}
static void paint_page(LtdCtx *c) {
    static const char *const material = "P_Color_00";
    LtdCtx saved = *c;
    for (int i = 0; i < GRID; i++) {
        float to[4];
        linear(to, shown(i));
        c->x[0] = window; c->x[1] = (uint64_t)(FIRST + i); c->x[2] = at(&material); c->x[3] = at(to);
        paint(c);
        *c = saved;
    }
}
static void paint_chip(LtdCtx *c) {                             /* another side: its colour on the palette button */
    static const char *const material = "P_Icon_00";
    uint64_t editor = ltd_read64(panel); int part = (int)ltd_read32(panel + 8), rgb; float to[4];
    if (part != EYES && part != EYEBROWS) return;
    if (!chip_colour(COLOUR, &rgb)) { float v[3]; common_colour(c, (int)(uint32_t)ask(c, GET, editor + LOOK_AT, (uint64_t)part, COLOUR, 0), v); for (int i = 0; i < 3; i++) to[i] = to_linear(v[i]); to[3] = 1; }
    else linear(to, rgb);
    ask(c, PAINT, at(&editor), CHIP, at(&material), at(to));
}
static void on_colours_open(LtdCtx *c, void *u) {
    (void)u;
    window = c->x[0];
    if (!ltd_read8(window + 21)) { page = 0; know_grid(c); }
    colours_open(c);
}
static struct { int on, rgb; } press;                           /* while the window works on a press */

static void on_colour_press(LtdCtx *c, void *u) {
    int n = (int)(uint32_t)c->x[1] - FIRST;
    (void)u;
    know_grid(c);
    press.on = 1; press.rgb = -1;
    if (page && n >= 0 && n < GRID) {
        press.rgb = shown(n);
        if (page != 2) hue = hue_of(press.rgb);
        c->x[1] = (uint64_t)(FIRST + nearest(press.rgb));       /* the look gets the nearest of the game's colours */
    }
    colour_press(c);
    press.on = 0;
}
static void on_set(LtdCtx *c, void *u) {
    uint64_t look = c->x[0]; int part = (int)(uint32_t)c->x[1], prop = (int)(uint32_t)c->x[2], rgb = press.rgb;
    (void)u;
    if (!press.on || !look || (prop != COLOUR && prop != COLOUR_2) || part < 0 || part >= PARTS) { set(c); return; }
    if (side && has_sides(part)) {                              /* one eye: the look keeps its colour, this side gets its own */
        if (rgb < 0) { float v[3]; common_colour(c, (int)(uint32_t)c->x[3], v); rgb = (int)(v[0] * 255 + 0.5f) << 16 | (int)(v[1] * 255 + 0.5f) << 8 | (int)(v[2] * 255 + 0.5f); }
        extras_set(look, part, prop, side, rgb);
        return;
    }
    extras_drop(look, part, prop, -1);
    if (rgb >= 0) extras_set(look, part, prop, BOTH, rgb);
    set(c);
}

/* ---------------------------------------------------------------- ZL, ZR and the line that says what they do */
static uint64_t full_key, handheld; static uint64_t down; static volatile uint64_t pressed;
static void buttons(uint64_t states, int count) {               /* a number, the buttons, two sticks, flags; the newest first */
    if (count <= 0 || !(ltd_read32(states + 0x20) & 1)) return;
    uint64_t now = ltd_read64(states + 8);
    __sync_fetch_and_or(&pressed, now & ~down);
    down = now;
}
static void on_full_key(LtdCtx *c, void *u) { uint64_t to = c->x[0]; (void)u; api->call(c, full_key); buttons(to, (int)c->x[0]); }
static void on_handheld(LtdCtx *c, void *u) { uint64_t to = c->x[0]; (void)u; api->call(c, handheld); buttons(to, (int)c->x[0]); }

/* recipe.json puts two more keys behind Undo; this is what they say */
static struct { const char *pane, *label; uint16_t text[24]; } hint[4] = {{"L_Key_03/T_Key_00", "FreeMiiParts_Key1", {0}}, {"L_Key_03/T_KeyTxt_00", "FreeMiiParts_Text1", {0}},
    {"L_Key_04/T_Key_00", "FreeMiiParts_Key2", {0}}, {"L_Key_04/T_KeyTxt_00", "FreeMiiParts_Text2", {0}}};
static void write_text(int i, const char *text) { int n = 0; while (*text && n < 23) hint[i].text[n++] = (uint8_t)*text++; hint[i].text[n] = 0; }
static void write_hints(void) {
    static const char *const pages[PAGES] = {"100 colors", "Rainbow", "Shades", "Hues"}, *const sides[3] = {"Both sides", "Left side", "Right side"};
    int open = window && ltd_read8(window + 21); const char *text = "";
    if (part_now >= 0) text = has_sides(part_now) ? sides[side] : "";
    write_text(1, text); write_text(3, open ? pages[page] : "");
    hint[0].text[0] = *text ? 0xe0e6 : 0; hint[2].text[0] = open ? 0xe0e7 : 0;             /* the pictures of ZL and ZR in the game's font */
}
static void on_message(LtdCtx *c, void *u) {
    const char *label = (const char *)(uintptr_t)c->x[1]; uint64_t result = c->x[8]; const uint16_t *mine = 0;
    (void)u;
    for (int i = 0; label && label[0] == 'F' && i < 4; i++) if (!strcmp(label, hint[i].label)) mine = hint[i].text;
    message(c);
    if (!mine) return;
    int n = 0;
    while (mine[n]) n++;
    ltd_write64(result, at(mine)); ltd_write32(result + 8, (uint32_t)n);
}
static void on_frame(LtdCtx *c, void *u) {
    static int last = -1; static uint64_t screen; static unsigned long before;
    unsigned long time_now = GetTickCount(), gap = time_now - before;
    uint64_t editor = c->x[0], now = __sync_fetch_and_and(&pressed, 0);
    (void)u;
    int open = window && ltd_read64(window) == editor && ltd_read8(window + 21);
    before = time_now;
    if (screen != editor || gap > 1000) {                       /* the editor was opened (the next one is often at the same address) */
        screen = editor; last = -1; side = 0; if (!open) window = 0; }
    if (now & ZL && part_now >= 0 && has_sides(part_now)) { side = (side + 1) % 3; if (panel && ltd_read64(panel) == editor) paint_chip(c); }
    if (now & ZR && open) { page = (page + 1) % PAGES; paint_page(c); }
    int state = side | page << 2 | open << 4 | (part_now + 1) << 5;
    if (state != last) {
        last = state;
        write_hints();
        for (int i = 0; i < 4; i++) ask(c, SET_TEXT, editor, 0, at(&hint[i].pane), at(&hint[i].label));
    }
    frame(c);
}

int editor_init(const LtdApi *a) {
    const struct { uint64_t function; LtdHook hook; LtdOrig *orig; } all[] = {
        {FRAME, on_frame, &frame}, {STEP_UP, on_step_up, &step_up}, {STEP_DOWN, on_step_down, &step_down}, {STEP_UP_2, on_step_up_2, &step_up_2}, {STEP_DOWN_2, on_step_down_2, &step_down_2},
        {AT_LOWEST, on_at_lowest, &at_lowest}, {AT_HIGHEST, on_at_highest, &at_highest},
        {AT_LOWEST_2, on_at_lowest_2, &at_lowest_2}, {AT_HIGHEST_2, on_at_highest_2, &at_highest_2}, {HAS, on_has, &has}, {RESET, on_reset, &reset}, {RESET_ALL, on_reset_all, &reset_all}, {RESET_ALL_2, on_reset_all_2, &reset_all_2}, {IS_NORMAL, on_is_normal, &is_normal},
        {SET, on_set, &set}, {COLOURS_OPEN, on_colours_open, &colours_open}, {COLOUR_PRESS, on_colour_press, &colour_press}, {PAINT, on_paint, &paint},
        {MESSAGE, on_message, &message}};
    int ok = 1;
    api = a;
    for (unsigned i = 0; i < sizeof all / sizeof *all; i++) if (!a->hook(all[i].function, all[i].hook, 0, all[i].orig)) { ok = 0; a->log("[Free Mii Parts] cannot hook %llx", (unsigned long long)all[i].function); }
    ok &= a->hook_import("_ZN2nn3hid13GetNpadStatesEPNS0_16NpadFullKeyStateEiRKj", on_full_key, 0, &full_key);
    ok &= a->hook_import("_ZN2nn3hid13GetNpadStatesEPNS0_17NpadHandheldStateEiRKj", on_handheld, 0, &handheld);
    return ok;
}
