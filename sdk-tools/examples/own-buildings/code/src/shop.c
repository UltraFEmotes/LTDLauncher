/* Shops with their own stock.
 *
 * Whatever shows goods (shops, wardrobe, pantry) is a shelf: an object with the numbers of the things on it. One function of the
 * game fills them all. While the player is in one of our shops, it may only put our goods there. The shop ends when its screen closes:
 * the ordinary shop and the pantry show everything again. */
#include "buildings.h"
#define FILL     0x7101ce793cull                               /* x0 = the shelf: empty it, fill it again, sort it */
#define UNLOCKED 0x7101ce73d4ull                               /* shelf, number: does the island know this food? */
enum { COUNT = 176, THINGS = 184, FREE = 192, SOURCE = 12,     /* the shelf: how many, a list of pointers to {number, variation}, unused ones; SOURCE >= 0: not "all that fit", e.g. today's specials */
       HOW_MANY = 56, NUMBER_AT = 64, ID_OF = 232,             /* its functions: all things there are, the number of the nth, the id of a number (the hash of its key) */
       SHOPS = 16, GOODS = 100, SPECIALS = 4 };
static struct { uint32_t kind; int count; uint32_t goods[GOODS]; } shop[SHOPS];
static int shops, now = -1, open, waited;
static __thread int filling;
static LtdOrig fill, unlocked;

static uint64_t method(LtdCtx *c, uint64_t shelf, int which, uint64_t a) { return ltd_ask_game(c, ltd_read64(ltd_read64(shelf) + (uint64_t)which), shelf, a, 0, 0, 0); }
static int in_stock(uint32_t id) { for (int i = 0; i < shop[now].count; i++) if (shop[now].goods[i] == id) return 1; return 0; }

static void specials(LtdCtx *c, uint64_t shelf) {              /* the first of our goods instead of the game's specials */
    int all = (int)method(c, shelf, HOW_MANY, 0), n = 0;
    uint64_t things = ltd_read64(shelf + THINGS);
    for (int k = 0; k < shop[now].count && n < SPECIALS; k++)
        for (int i = 0; i < all; i++) {
            uint32_t number = (uint32_t)method(c, shelf, NUMBER_AT, (uint64_t)i);
            if ((uint32_t)method(c, shelf, ID_OF, number) != shop[now].goods[k]) continue;
            uint64_t thing = ltd_read64(shelf + FREE);
            if (!thing) return;
            ltd_write64(shelf + FREE, ltd_read64(thing));
            ltd_write32(thing, number); ltd_write32(thing + 4, (uint32_t)-1);
            ltd_write64(things + 8 * (uint64_t)n++, thing);
            ltd_write32(shelf + COUNT, (uint32_t)n);
            break;
        }
}
static void on_fill(LtdCtx *c, void *user) {
    uint64_t shelf = c->x[0], things = ltd_read64(shelf + THINGS);
    (void)user;
    if (now < 0 || !things) { fill(c); return; }
    int special = (int)ltd_read32(shelf + SOURCE) >= 0;
    filling = 1;
    fill(c);
    filling = 0;
    int count = (int)ltd_read32(shelf + COUNT), n = 0;
    for (int i = 0; i < count; i++) {
        uint64_t thing = ltd_read64(things + 8 * (uint64_t)i);
        if (!special && in_stock((uint32_t)method(c, shelf, ID_OF, ltd_read32(thing)))) { ltd_write64(things + 8 * (uint64_t)n++, thing); continue; }
        ltd_write64(thing, ltd_read64(shelf + FREE)); ltd_write64(shelf + FREE, thing);
    }
    ltd_write32(shelf + COUNT, (uint32_t)n);
    if (special) specials(c, shelf);
}
static void on_unlocked(LtdCtx *c, void *user) {               /* what our shop sells is always there */
    uint64_t shelf = c->x[0]; uint32_t number = (uint32_t)c->x[1];
    (void)user;
    unlocked(c);
    if (filling && !(c->x[0] & 1) && in_stock((uint32_t)method(c, shelf, ID_OF, number))) c->x[0] = 1;
}

static void watch(LtdCtx *c) {                                  /* once per frame */
    static const char *const screens[] = {"ItemListShopFood", "ItemListShopGoods", "ItemListShopCloth", "ItemListShopInterior", "ItemListShopBuilding"};
    if (now < 0) return;
    int shown = 0;
    for (int i = 0; i < 5 && !shown; i++) shown = ltd_screen_shown(c, screens[i]);
    if (shown) open = 1;
    else if (open || ++waited > 900) now = -1;                 /* closed, or it never opened */
}
void shop_entered(uint32_t kind) {
    now = -1; open = waited = 0;
    for (int i = 0; i < shops; i++) if (kind && shop[i].kind == kind) now = i;
}

static char *word(char **at, const char *ends) {               /* the next word, without the blanks around it */
    char *s = *at + strspn(*at, " \t"), *e = s + strcspn(s, ends);
    *at = *e ? e + 1 : e;
    while (e > s && (e[-1] == ' ' || e[-1] == '\t' || e[-1] == '\r')) e--;
    *e = 0;
    return s;
}
int shop_init(void) {
    static char text[1 << 16];
    if (ltd_read_mod_file(api, "settings.txt", text, sizeof text) < 0) { api->log("[Own Buildings] no settings.txt"); return 0; }
    for (char *line = strtok(text, "\n"); line && shops < SHOPS; line = strtok(0, "\n")) {
        if (strncmp(line, "shop:", 5)) continue;
        char *at = line + 5;
        shop[shops].kind = ltd_hash(word(&at, "="));
        while (*at && shop[shops].count < GOODS) { const char *key = word(&at, ","); if (*key) shop[shops].goods[shop[shops].count++] = ltd_hash(key); }
        shops++;
    }
    return ltd_every_frame(watch) && api->hook(FILL, on_fill, 0, &fill) && api->hook(UNLOCKED, on_unlocked, 0, &unlocked);
}