/* ltdpage.h - a menu page of your own: tabs, switches, drop-downs, text boxes and buttons (game 1.0.0).
 *
 *   static int rain = 1, season; static char name[40] = "Sunny";
 *   static const char *const seasons[] = {"Spring", "Summer", "Autumn", "Winter"};
 *
 *   static void scene(void *data) {
 *       ltd_page("Weather");
 *       ltd_page_tab("Sky");                                     (tabs are optional: up to 5, with 6 rows each)
 *       ltd_page_switch("Let it rain", &rain);
 *       ltd_page_choice("Season", &season, seasons, 4);          (a drop-down: up to 12 answers)
 *       ltd_page_tab("Names");
 *       ltd_page_text("Name of the storm", name, sizeof name);   (a text box)
 *       int start = ltd_page_button("Start a storm", "Start");
 *       int pressed = ltd_page_show();                           (waits for the player; what they change is in your variables)
 *       if (pressed == start) ltd_say("%s is coming!", name);    (LTD_PAGE_OK: OK, LTD_PAGE_BACK: the player went back)
 *   }
 *
 *   in tomo_mod_init:   ltd_page_init(api, "WeatherPage") && ltd_on_keys(LTD_KEY_L | LTD_KEY_R, scene, 0);
 *                       (the scene starts when the player holds L and R together on the island)
 *
 * The page itself has to be added to the mod once: a step {"do": "page add", "page": "WeatherPage"} in recipe.json, or
 * ltdkit page add WeatherPage --mod MODDIR. One page per mod is enough: each ltd_page() starts an empty one.
 * ltd_page_show() may be called again: the page comes back as it was, so a button can do something and return to it. */
#ifndef LTDPAGE_H
#define LTDPAGE_H
#include "ltdscene.h"

enum { LTD_PAGE_BACK = -1, LTD_PAGE_OK = 0 };                  /* what ltd_page_show() returns, or a button's number */
enum { LTD_KEY_A = 1, LTD_KEY_B = 2, LTD_KEY_X = 4, LTD_KEY_Y = 8, LTD_KEY_STICK_L = 16, LTD_KEY_STICK_R = 32, LTD_KEY_L = 64, LTD_KEY_R = 128,
       LTD_KEY_ZL = 256, LTD_KEY_ZR = 512, LTD_KEY_PLUS = 1024, LTD_KEY_MINUS = 2048 };      /* for ltd_on_keys(); add them up with | */
enum { LTDP_TABS = 5, LTDP_ROWS = 6, LTDP_PICKS = 12, LTDP_ITEMS = LTDP_TABS * LTDP_ROWS, LTDP_LABEL = 100 };

/* ---- what the game has (1.0.0) ---- */
#define LTDG_MAKE_SCREEN 0x71004a9a90ull                       /* the island's memory, the hash of a name: makes that screen */
#define LTDG_END_SCREENS 0x710215dc64ull                       /* the island goes away, its screens first */
#define LTDG_END_SCREEN  0x7100246ff4ull
#define LTDG_PANE_TEXT   0x7100958c5cull                       /* a layout, the name of a text, a message, 1, 0 */
#define LTDG_SET_SWITCH  0x7100865fa8ull                       /* switch, on; the player turns it without our help */
#define LTDG_NEXT_TO     0x71007a5104ull                       /* screen, 0 up 1 down 2 left 3 right, from this button number, to that one */
#define LTDG_POINT_AT    0x710231e644ull                       /* screen, button number, 0 */
enum { LTDG_TICK = 0x58, LTDG_NO_TICK = 0x48, LTDG_IS_ON = 137 };      /* in a button's own function table; in a switch: is it on? */
enum { LTDP_TAB = 100, LTDP_SWITCH = 110, LTDP_BUTTON = 120, LTDP_PICK = 130, LTDP_DONE = 150 };      /* our numbers for the buttons */

enum { LTDP_IS_SWITCH, LTDP_IS_CHOICE, LTDP_IS_TEXT, LTDP_IS_BUTTON };
typedef struct {
    int kind, tab, row, count, size;
    char label[LTDP_LABEL], word[LTDP_LABEL];
    int *value;
    char *text;
    const char *const *list;
} LtdpItem;
typedef struct { int keys; void (*scene)(void *data); void *data; } LtdpKeys;
typedef struct {
    volatile int want, result;                                 /* want: 1 show it, 0 nothing to do */
    int state, tab, tabs, items, picking, back, held, point, wait, drawn, from;
    char name[32], title[LTDP_LABEL], tab_name[LTDP_TABS][LTDP_LABEL];
    LtdpItem item[LTDP_ITEMS];
    uint16_t wide[30][LTDP_LABEL];
    char shown[30][LTDP_LABEL];
    LtdMessage message;
    LtdOrig make, end;
    LtdpKeys open[4];
    int opens;
} LtdpState;
LTDS_SHARED LtdpState ltdp = {0};

/* ---- the pieces ---- */
static uint64_t ltdp_at(const void *p) { return (uint64_t)(uintptr_t)p; }
static uint64_t ltdp_pane(LtdCtx *c, uint64_t layout, const char *name) { return ltd_ask_game(c, LTDG_FIND_PANE, layout, ltdp_at(name), 0, 0, 0); }
static void ltdp_show(LtdCtx *c, uint64_t screen, const char *kind, int i, int yes) {
    static char name[32];
    ltd_scene_api->format(name, sizeof name, "%s_%02d", kind, i);
    uint64_t p = ltdp_pane(c, ltd_read64(screen + 0x28), name);
    if (p) ltd_write8(p + 0x58, (uint8_t)((ltd_read8(p + 0x58) & ~1) | (yes ? 1 : 0) | 0x10));
}
static void ltdp_place(LtdCtx *c, uint64_t screen, const char *kind, int i, float x) {
    static char name[32];
    ltd_scene_api->format(name, sizeof name, "%s_%02d", kind, i);
    uint64_t p = ltdp_pane(c, ltd_read64(screen + 0x28), name);
    if (p) { *(float *)(uintptr_t)(p + 0x30) = x; ltd_write8(p + 0x58, ltd_read8(p + 0x58) | 0x10); }
}
/* the next button of the screen, and its name; start with 0 */
static uint64_t ltdp_next(uint64_t screen, uint64_t last, const char **name) {
    uint64_t head = ltd_read64(screen + 48), p = !head ? 0 : last ? ltd_read64(last + 16) : ltd_read64(head + 16);
    if (!p || p == head + 8) return 0;
    *name = (const char *)(uintptr_t)ltd_read64(p + 16);
    return p - 8;
}
static uint64_t ltdp_button(uint64_t screen, int number) {
    const char *name;
    for (uint64_t b = 0; (b = ltdp_next(screen, b, &name)) != 0;) if ((int)ltd_read32(b + 0x44) == number) return b;
    return 0;
}
static void ltdp_tick(LtdCtx *c, uint64_t screen, int number, int on) {
    uint64_t b = ltdp_button(screen, number);
    if (b) ltd_ask_game(c, ltd_read64(ltd_read64(b) + (on ? LTDG_TICK : LTDG_NO_TICK)), b, 0, 0, 0, 0);
}
/* Words for a text of this layout. Ones with more letters than fit are drawn narrower. A text that is there already is left alone:
 * a new one is not to be seen for one frame. */
static void ltdp_words(LtdCtx *c, uint64_t layout, const char *name, const char *words, int slot, int fit, float scale) {
    int size = 0;
    if (!strcmp(ltdp.shown[slot], words)) return;
    ltd_scene_api->format(ltdp.shown[slot], LTDP_LABEL, "%s", words);
    uint64_t message = ltd_message(&ltdp.message, ltdp.wide[slot], LTDP_LABEL, words), p = ltdp_pane(c, layout, name);
    if (!p) return;
    for (int i = 0; ltdp.wide[slot][i]; i++) size += ltdp.wide[slot][i] < 0x2000 ? 1 : 2;
    *(float *)(uintptr_t)(p + 0x48) = size > fit ? scale * (float)fit / (float)size : scale;
    *(float *)(uintptr_t)(p + 0x4c) = scale;
    ltd_write8(p + 0x58, ltd_read8(p + 0x58) | 0x10);
    ltd_ask_game(c, LTDG_PANE_TEXT, layout, ltdp_at(name), message, 1, 0);
}
static void ltdp_on_button(LtdCtx *c, uint64_t screen, int number, const char *words, int slot, int fit, float scale) {
    uint64_t b = ltdp_button(screen, number);
    if (b) ltdp_words(c, ltd_read64(b + 0x20), "T_Text_00", words, slot, fit, scale);
}

/* When the page is made: every button gets its number. The hand only goes to buttons that signed up for it and have a piece to
 * point at (+0x60); the ones made from tabs have neither, so they sign up here with their own box (+0x58). heap: the island's
 * memory for its screens, which is closed once all of them are made. */
static void ltdp_ready(LtdCtx *c, uint64_t screen, uint64_t heap) {
    static const struct { const char *name; int number; } kinds[] = {{"L_Tab_", LTDP_TAB}, {"L_Switch_", LTDP_SWITCH}, {"L_Button_", LTDP_BUTTON}, {"L_Pick_", LTDP_PICK}, {"L_OK_", LTDP_DONE}};
    const char *name;
    for (uint64_t b = 0; (b = ltdp_next(screen, b, &name)) != 0;)
        for (int k = 0; k < 5; k++) {
            size_t n = strlen(kinds[k].name);
            if (!name || strncmp(name, kinds[k].name, n)) continue;
            ltd_write32(b + 0x44, (uint32_t)(kinds[k].number + (name[n] - '0') * 10 + name[n + 1] - '0'));
            if (k == 0 || k == 3) {
                uint64_t o = ltd_ask_game(c, ltd_read64(ltd_read64(screen) + 72), screen, heap, 0, 0, 0);
                if (!o) continue;
                ltd_write64(b + 0x60, ltd_read64(b + 0x58));
                ltd_ask_game(c, ltd_read64(ltd_read64(o) + 32), o, b, screen, 0, 0);
            }
        }
}

static LtdpItem *ltdp_row(int row) {
    for (int i = 0; i < ltdp.items; i++) if (ltdp.item[i].tab == ltdp.tab && ltdp.item[i].row == row) return &ltdp.item[i];
    return 0;
}
static const char *ltdp_word(const LtdpItem *o) {
    if (o->kind == LTDP_IS_CHOICE) return *o->value >= 0 && *o->value < o->count ? o->list[*o->value] : "...";
    if (o->kind == LTDP_IS_TEXT) return *o->text ? o->text : "...";
    return o->word;
}
static int ltdp_first(void) { LtdpItem *o = ltdp_row(0); return !o ? LTDP_DONE : o->kind == LTDP_IS_SWITCH ? LTDP_SWITCH : LTDP_BUTTON; }
/* Everything as it should look now: the rows of this tab, or what a drop-down offers. */
static void ltdp_draw(LtdCtx *c, uint64_t s) {
    uint64_t layout = ltd_read64(s + 0x28);
    LtdpItem *open = ltdp.picking ? &ltdp.item[ltdp.picking - 1] : 0;
    static char name[32];
    ltdp.drawn = 3;                                            /* frames until the switches have turned */
    ltdp_words(c, layout, "T_Title_00", open ? open->label : ltdp.title, 0, 24, 1.0f);
    for (int i = 0; i < LTDP_TABS; i++) {
        int here = !open && ltdp.tabs > 0 && i < ltdp.tabs;
        ltdp_show(c, s, "L_Tab", i, here);
        if (!here) continue;
        ltdp_place(c, s, "L_Tab", i, 250.0f * ((float)i - (float)(ltdp.tabs - 1) / 2.0f));
        ltdp_on_button(c, s, LTDP_TAB + i, ltdp.tab_name[i], 1 + i, 9, 1.0f);
        ltdp_tick(c, s, LTDP_TAB + i, i == ltdp.tab);
    }
    for (int i = 0; i < LTDP_ROWS; i++) {
        LtdpItem *o = open ? 0 : ltdp_row(i);
        ltdp_show(c, s, "N_Row", i, o != 0);
        ltdp_show(c, s, "L_Switch", i, o && o->kind == LTDP_IS_SWITCH);
        ltdp_show(c, s, "L_Button", i, o && o->kind != LTDP_IS_SWITCH);
        if (!o) continue;
        ltd_scene_api->format(name, sizeof name, "T_Row_%02d", i);
        ltdp_words(c, layout, name, o->label, 6 + i, 32, 1.0f);
        if (o->kind == LTDP_IS_SWITCH) { uint64_t b = ltdp_button(s, LTDP_SWITCH + i); if (b) ltd_ask_game(c, LTDG_SET_SWITCH, b, *o->value != 0, 0, 0, 0); }
        else ltdp_on_button(c, s, LTDP_BUTTON + i, ltdp_word(o), 12 + i, 14, 1.0f);
    }
    for (int i = 0; i < ltdp.tabs && !open; i++) ltd_ask_game(c, LTDG_NEXT_TO, s, 1, (uint64_t)(LTDP_TAB + i), (uint64_t)ltdp_first(), 0);
    if (ltdp.tabs && !open && ltdp_row(0)) ltd_ask_game(c, LTDG_NEXT_TO, s, 0, (uint64_t)ltdp_first(), (uint64_t)(LTDP_TAB + ltdp.tab), 0);
    for (int i = 0; i < LTDP_PICKS; i++) {
        int here = open && i < open->count;
        ltdp_show(c, s, "L_Pick", i, here);
        if (!here) continue;
        ltdp_on_button(c, s, LTDP_PICK + i, open->list[i], 18 + i, 13, 1.0f);
        ltdp_tick(c, s, LTDP_PICK + i, i == *open->value);
    }
}
static int ltdp_pressed(LtdCtx *c, uint64_t s, int number) { return (int)(ltd_ask_game(c, LTDG_PRESSED, s, (uint64_t)number, 0, 0, 0) & 1); }
static void ltdp_point(int number) { ltdp.point = number; ltdp.wait = 3; }      /* the hand, as soon as that button is there to point at */

/* What was pressed just now: L and R go from tab to tab, + is the button at the bottom. ltdp.held: everything that is down. */
static int ltdp_keys(LtdCtx *c) {
    static const struct { const char *name; uint32_t id; } pads[] = {
        {"_ZN2nn3hid13GetNpadStatesEPNS0_16NpadFullKeyStateEiRKj", 0}, {"_ZN2nn3hid13GetNpadStatesEPNS0_16NpadJoyDualStateEiRKj", 0}, {"_ZN2nn3hid13GetNpadStatesEPNS0_17NpadHandheldStateEiRKj", 32}};
    int held = 0, now;
    for (int i = 0; i < 3; i++) {
        uint64_t pad[16] = {0}, ask = ltd_scene_api->import_address(pads[i].name);
        uint32_t id = pads[i].id;
        if (!ask) continue;
        ltd_ask_game(c, ask, ltdp_at(pad), 1, ltdp_at(&id), 0, 0);
        held |= (int)(pad[1] & 0xfff);
    }
    now = held & ~ltdp.held;
    ltdp.held = held;
    return now;
}

/* ---- once per frame, on the game's thread ---- */
enum { LTDP_IDLE, LTDP_OPENING, LTDP_OPEN, LTDP_CLOSING };
static void ltdp_opener(LtdCtx *c) {                           /* does the player hold the keys of a page? */
    int before = ltdp.held;
    ltdp_keys(c);
    for (int i = 0; i < ltdp.opens; i++) {
        int k = ltdp.open[i].keys;
        uint64_t back = (ltdp.held & k) == k && (before & k) != k && ltd_screen_shown(c, "Island") && !ltd_screen_shown(c, "Dialog") ? ltd_screen(c, "CommonMenuBG") : 0;
        if (back && (ltd_ask_game(c, LTDG_IS_CLOSED, back, 0, 0, 0, 0) & 1)) ltd_scene(ltdp.open[i].scene, ltdp.open[i].data);
    }
}
static void ltdp_frame(LtdCtx *c) {
    if (!ltdp.want) { if (ltdp.opens) ltdp_opener(c); return; }
    uint64_t s = ltd_screen(c, ltdp.name), back = ltd_screen(c, "CommonMenuBG");      /* the yellow menu background is a screen too */
    if (!s) { ltd_scene_api->log("[ltdpage] the game has no page %s: does the mod have the step \"page add\"?", ltdp.name); ltdp.result = LTD_PAGE_BACK; ltdp.want = 0; return; }
    int open = (int)(ltd_ask_game(c, LTDG_IS_OPEN, s, 0, 0, 0, 0) & 1), closed = (int)(ltd_ask_game(c, LTDG_IS_CLOSED, s, 0, 0, 0, 0) & 1);
    if (ltdp.state == LTDP_IDLE) {
        if (!closed) return;
        if (back && !ltdp.back && !(ltd_ask_game(c, LTDG_IS_CLOSED, back, 0, 0, 0, 0) & 1)) return;      /* another menu is open, perhaps another mod's page */
        ltds_lock(c, 0);
        if (back && (ltd_ask_game(c, LTDG_IS_CLOSED, back, 0, 0, 0, 0) & 1)) { ltdp.back = 1; ltd_screen_open(c, back); }
        ltdp.picking = 0;
        memset(ltdp.shown, 0, sizeof ltdp.shown);
        ltdp_draw(c, s);
        ltd_screen_open(c, s);
        ltdp_draw(c, s);
        ltd_ask_game(c, LTDG_POINT_AT, s, (uint64_t)(ltdp.from ? ltdp.from : ltdp_first()), 0, 0, 0);      /* back where the hand was */
        ltdp.wait = 0;
        ltdp.state = LTDP_OPENING;
        return;
    }
    if (ltdp.state == LTDP_OPENING) {                          /* (opening takes the ticks off again) */
        if (open) { ltdp_draw(c, s); ltdp.state = LTDP_OPEN; }
        return;
    }
    if (ltdp.state == LTDP_CLOSING) {
        if (!closed) return;
        if (ltdp.back && !(ltdp.result > 0 && ltdp.item[ltdp.result - 1].kind == LTDP_IS_TEXT)) { ltd_screen_close(c, back); ltdp.back = 0; }      /* (the text entry keeps it) */
        ltdp.state = LTDP_IDLE;
        __sync_synchronize();
        ltdp.want = 0;
        return;
    }
    int result = -2, keys = ltdp_keys(c);
    if (ltdp.drawn) ltdp.drawn--;
    if (ltdp.wait && !--ltdp.wait && open) ltd_ask_game(c, LTDG_POINT_AT, s, (uint64_t)ltdp.point, 0, 0, 0);
    if (closed) result = LTD_PAGE_BACK;
    else if (!open) return;
    else if (ltdp.picking) {
        LtdpItem *o = &ltdp.item[ltdp.picking - 1];
        int done = keys & LTD_KEY_PLUS || ltdp_pressed(c, s, LTDP_DONE) || (ltd_ask_game(c, LTDG_WENT_BACK, 0, 0, 0, 0, 0) & 1);
        for (int i = 0; i < o->count; i++) if (ltdp_pressed(c, s, LTDP_PICK + i)) { *o->value = i; done = 1; }
        if (done) { ltdp.picking = 0; ltdp_draw(c, s); ltdp_point(LTDP_BUTTON + o->row); }
        return;
    } else if (keys & LTD_KEY_PLUS || ltdp_pressed(c, s, LTDP_DONE)) result = LTD_PAGE_OK;
    else if (ltd_ask_game(c, LTDG_WENT_BACK, 0, 0, 0, 0, 0) & 1) result = LTD_PAGE_BACK;
    else {
        int to = ltdp.tabs < 2 ? ltdp.tab : ltdp.tab + !!(keys & LTD_KEY_R) - !!(keys & LTD_KEY_L), by_hand = 0;      /* (a press counts for several frames) */
        for (int i = 0; i < ltdp.tabs && ltdp.tabs > 1; i++) if (i != ltdp.tab && ltdp_pressed(c, s, LTDP_TAB + i)) { to = i; by_hand = 1; }
        if (to < 0) to = ltdp.tabs - 1;
        if (to >= ltdp.tabs) to = 0;
        if (to != ltdp.tab) {
            ltdp.tab = to;
            ltdp_draw(c, s);
            if (!by_hand) ltdp_point(ltdp_first());
            return;
        }
        for (int i = 0; i < LTDP_ROWS && result == -2; i++) {
            LtdpItem *o = ltdp_row(i);
            if (!o) continue;
            if (o->kind == LTDP_IS_SWITCH) { uint64_t b = ltdp_button(s, LTDP_SWITCH + i); if (b && !ltdp.drawn) *o->value = ltd_read8(b + LTDG_IS_ON) & 1; }
            else if (ltdp_pressed(c, s, LTDP_BUTTON + i)) {
                if (o->kind != LTDP_IS_CHOICE) { result = (int)(o - ltdp.item) + 1; break; }
                ltdp.picking = (int)(o - ltdp.item) + 1;
                ltdp_draw(c, s);
                ltdp_point(LTDP_PICK + (*o->value >= 0 && *o->value < o->count ? *o->value : 0));
                return;
            }
        }
    }
    if (result == -2) return;
    ltdp.result = result;
    ltdp.from = result > 0 ? LTDP_BUTTON + ltdp.item[result - 1].row : 0;
    if (!closed) ltd_screen_close(c, s);
    ltds_lock(c, 1);
    ltdp.state = LTDP_CLOSING;
}

/* ---- the page comes and goes with the island ---- */
static void ltdp_make(LtdCtx *c, void *user) {
    LtdCtx own = *c;
    uint64_t memory = c->x[0];
    (void)user;
    ltdp.make(c);
    if ((uint32_t)own.x[1] != ltd_hash("CommonDarkBg")) return;      /* one of the island's 89 screens: ours goes along with it */
    own.x[1] = ltd_hash(ltdp.name);
    ltdp.make(&own);
    ltdp.state = LTDP_IDLE;
    if (own.x[0]) ltdp_ready(&own, own.x[0], memory);
}
static void ltdp_end(LtdCtx *c, void *user) {
    uint64_t s = ltd_screen(c, ltdp.name);
    (void)user;
    if (s) { ltd_ask_game(c, ltd_read64(ltd_read64(s) + LTDG_CLOSE), s, 0xfffffffcu, 0, 0, 0); ltd_ask_game(c, LTDG_END_SCREEN, s, 0, 0, 0, 0); }
    if (ltdp.want) { ltdp.result = LTD_PAGE_BACK; ltdp.want = 0; }
    ltdp.end(c);
}

/* ---- for your scene ---- */
/* Starts an empty page with this title. */
static void ltd_page(const char *title) {
    ltdp.items = ltdp.tabs = ltdp.tab = ltdp.from = 0;
    ltd_scene_api->format(ltdp.title, LTDP_LABEL, "%s", title);
}
/* What follows goes to a new tab. */
static void ltd_page_tab(const char *name) {
    if (ltdp.tabs == LTDP_TABS) { ltd_scene_api->log("[ltdpage] a page has room for %d tabs", LTDP_TABS); return; }
    ltd_scene_api->format(ltdp.tab_name[ltdp.tabs++], LTDP_LABEL, "%s", name);
}
static LtdpItem *ltdp_add(int kind, const char *label) {
    static LtdpItem none;
    int tab = ltdp.tabs ? ltdp.tabs - 1 : 0, row = 0;
    for (int i = 0; i < ltdp.items; i++) row += ltdp.item[i].tab == tab;
    LtdpItem *o = row < LTDP_ROWS ? &ltdp.item[ltdp.items++] : &none;
    if (o == &none) ltd_scene_api->log("[ltdpage] no room for \"%s\": a tab has %d rows", label, LTDP_ROWS);
    memset(o, 0, sizeof *o);
    o->kind = kind; o->tab = tab; o->row = row;
    ltd_scene_api->format(o->label, LTDP_LABEL, "%s", label);
    return o;
}
/* On or off: *on is 1 or 0. */
static void ltd_page_switch(const char *label, int *on) { ltdp_add(LTDP_IS_SWITCH, label)->value = on; }
/* One of up to 12 answers: *chosen is its number, from 0. */
static void ltd_page_choice(const char *label, int *chosen, const char *const *answers, int count) {
    LtdpItem *o = ltdp_add(LTDP_IS_CHOICE, label);
    o->value = chosen; o->list = answers; o->count = count > LTDP_PICKS ? LTDP_PICKS : count;
}
/* A text the player can change, in the game's own screen for typing. */
static void ltd_page_text(const char *label, char *text, int size) { LtdpItem *o = ltdp_add(LTDP_IS_TEXT, label); o->text = text; o->size = size; }
/* A button. Returns the number that ltd_page_show() gives back when it is pressed. */
static int ltd_page_button(const char *label, const char *word) {
    LtdpItem *o = ltdp_add(LTDP_IS_BUTTON, label);
    ltd_scene_api->format(o->word, LTDP_LABEL, "%s", word);
    return ltdp.items;
}
/* Shows the page and waits. Returns LTD_PAGE_OK, LTD_PAGE_BACK, or the number of the button that was pressed. */
static int ltd_page_show(void) {
    for (;;) {
        ltdp.result = LTD_PAGE_BACK;
        __sync_synchronize();
        ltdp.want = 1;
        while (ltdp.want) Sleep(5);
        __sync_synchronize();
        LtdpItem *o = ltdp.result > 0 ? &ltdp.item[ltdp.result - 1] : 0;
        if (!o || o->kind != LTDP_IS_TEXT) return ltdp.result;
        ltd_type(o->text, o->size, o->label, 0, 0);
    }
}
/* Starts a scene whenever the player holds these keys together on the island and no menu is open. Up to 4; call it in tomo_mod_init. */
static int ltd_on_keys(int keys, void (*scene)(void *data), void *data) {
    if (ltdp.opens == 4 || !keys) return 0;
    ltdp.open[ltdp.opens].keys = keys; ltdp.open[ltdp.opens].scene = scene; ltdp.open[ltdp.opens++].data = data;
    return 1;
}
/* name: the page this mod added with "page add". Starts ltdscene.h too. */
static int ltd_page_init(const LtdApi *api, const char *name) {
    if (!ltd_scene_init(api)) return 0;
    if (ltdp.name[0]) return 1;
    api->format(ltdp.name, sizeof ltdp.name, "%s", name);
    return ltd_every_frame(ltdp_frame) && api->hook(LTDG_MAKE_SCREEN, ltdp_make, 0, &ltdp.make) && api->hook(LTDG_END_SCREENS, ltdp_end, 0, &ltdp.end);
}
#endif
