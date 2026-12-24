/* Own Buildings: an example for LTDSDK 0.2.1 (game 1.0.0).
 *
 * "ltdkit place clone ... --shop NAME" and "--code NAME" give a copied building a number of its own: the hash of the name. Here it
 * is seen again when the player enters the building. */
#include "buildings.h"
#define KIND_OF    0x710052f540ull                             /* x0 = a building: its number, the hash of ItemShop, PhotoStudio, ... or of our name */
#define IS_SHOP    0x7101782e60ull                             /* x0 = a building; the game asks this when it was entered */
#define ENTERED    0x71006c6f54ull                             /* ... from here */
const LtdApi *api;
static LtdOrig is_shop;

static void on_is_shop(LtdCtx *c, void *user) {
    uint64_t building = c->x[0]; int entered = c->x[30] == ENTERED;
    (void)user;
    is_shop(c);
    if (!entered) return;
    uint32_t kind = (uint32_t)ltd_ask_game(c, KIND_OF, building, 0, 0, 0, 0);
    shop_entered(kind);
    if (kind == ltd_hash("JudgmentBay")) ltd_scene(judgment_bay, 0);
}

LTD_EXPORT int tomo_mod_init(const LtdApi *a) {
    api = a;
    if (strcmp(a->game_version, "1.0.0") != 0) { a->log("[Own Buildings] made for game 1.0.0"); return 0; }
    int ok = shop_init() && ltd_scene_init(a) && a->hook(IS_SHOP, on_is_shop, 0, &is_shop);
    a->log("[Own Buildings] %s", ok ? "ready" : "a function could not be hooked");
    return 1;
}